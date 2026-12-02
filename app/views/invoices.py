import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from ..decorators import role_required
from ..forms import InvoiceForm
from ..models import Appointment, Prescription, Invoice, Medicine, Service

from .payments import confirm_invoice_payment, sepay_enabled, sepay_qr_url


def _medicine_amounts_by_appointment(appointments):
    appointment_ids = [appointment.pk for appointment in appointments]
    totals = {appointment_id: 0 for appointment_id in appointment_ids}
    prescription_rows = list(
        Prescription.objects.filter(appointment_id__in=appointment_ids)
        .values_list("appointment_id", "medicines")
    )
    parsed_rows = []
    legacy_medicine_ids = set()

    for appointment_id, medicine_data in prescription_rows:
        try:
            items = json.loads(medicine_data or "[]")
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                quantity = int(item.get("quantity", 0))
            except (TypeError, ValueError):
                continue
            if quantity <= 0:
                continue

            unit_price = item.get("unit_price")
            try:
                parsed_unit_price = int(unit_price) if unit_price is not None else None
            except (TypeError, ValueError):
                parsed_unit_price = None
            medicine_id = item.get("medicine_id")
            if parsed_unit_price is None and medicine_id is not None:
                try:
                    legacy_medicine_ids.add(int(medicine_id))
                except (TypeError, ValueError):
                    pass
            parsed_rows.append((appointment_id, medicine_id, quantity, parsed_unit_price))

    legacy_prices = dict(
        Medicine.objects.filter(pk__in=legacy_medicine_ids).values_list("pk", "price")
    )
    for appointment_id, medicine_id, quantity, unit_price in parsed_rows:
        if unit_price is None:
            try:
                unit_price = legacy_prices.get(int(medicine_id), 0)
            except (TypeError, ValueError):
                unit_price = 0
        totals[appointment_id] += unit_price * quantity

    return totals


@login_required
@role_required("admin", "reception")
def invoice_list(request):
    invoices = Invoice.objects.select_related(
        "appointment", "appointment__patient", "appointment__doctor", "service"
    ).order_by("-id")
    for invoice in invoices:
        invoice.payment_qr_url = sepay_qr_url(invoice) if invoice.status == "Chưa thanh toán" else ""
    appointments = Appointment.objects.select_related("patient", "service").order_by("-appt_date")
    services = Service.objects.all().order_by("name")
    medicine_amounts = _medicine_amounts_by_appointment(appointments)
    invoiced_medicine_amounts = dict(
        Invoice.objects.filter(appointment_id__in=medicine_amounts)
        .values("appointment_id")
        .annotate(total=Sum("medicine_amount"))
        .values_list("appointment_id", "total")
    )
    appointment_options = [
        {
            "appointment": appointment,
            "medicine_amount": max(
                0,
                medicine_amounts[appointment.pk] - invoiced_medicine_amounts.get(appointment.pk, 0),
            ),
        }
        for appointment in appointments
    ]
    return render(request, "app/invoices.html", {
        "invoices": invoices,
        "appointment_options": appointment_options,
        "services": services,
        "form": InvoiceForm(),
        "sepay_enabled": sepay_enabled(),
    })


@login_required
@role_required("admin", "reception")
def invoice_create(request):
    if request.method == "POST":
        form = InvoiceForm(request.POST)
        if form.is_valid():
            appointment = form.cleaned_data["appointment"]
            with transaction.atomic():
                locked_appointment = Appointment.objects.select_for_update().get(pk=appointment.pk)
                prescription_amount = _medicine_amounts_by_appointment([locked_appointment])[locked_appointment.pk]
                already_billed = Invoice.objects.filter(
                    appointment=locked_appointment
                ).aggregate(total=Sum("medicine_amount"))["total"] or 0
                medicine_amount = max(0, prescription_amount - already_billed)
                service_amount = form.cleaned_data["amount"]
                gross_amount = service_amount + medicine_amount
                insurance_status = form.cleaned_data["insurance_status"]
                insurance_covered_amount = form.cleaned_data["insurance_covered_amount"] or 0
                if insurance_covered_amount > gross_amount:
                    form.add_error(
                        "insurance_covered_amount",
                        "Số tiền BHYT chi trả không thể lớn hơn tổng chi phí.",
                    )
                    messages.error(request, "Không thể tạo hóa đơn. Vui lòng kiểm tra số tiền BHYT.")
                    return redirect("invoice_list")

                invoice = form.save(commit=False)
                invoice.appointment = locked_appointment
                card_number = form.cleaned_data["insurance_card_number"]
                if card_number and locked_appointment.insurance_number not in ("", card_number):
                    messages.error(request, "Mã thẻ BHYT của lượt khám đã được cập nhật. Vui lòng đối chiếu lại trước khi tạo hóa đơn.")
                    return redirect("invoice_list")
                if card_number and not locked_appointment.insurance_number:
                    locked_appointment.has_insurance = True
                    locked_appointment.insurance_number = card_number
                    locked_appointment.save(update_fields=["has_insurance", "insurance_number"])
                invoice.service_amount = service_amount
                if invoice.service is None and locked_appointment.service_id:
                    invoice.service = locked_appointment.service
                invoice.medicine_amount = medicine_amount
                invoice.insurance_status = insurance_status
                invoice.insurance_covered_amount = insurance_covered_amount
                if insurance_status == "verified":
                    invoice.insurance_verified_by = request.user
                    invoice.insurance_verified_at = timezone.now()
                else:
                    invoice.insurance_verified_by = None
                    invoice.insurance_verified_at = None
                invoice.amount = gross_amount - insurance_covered_amount
                method = request.POST.get("payment_method", "cash")
                invoice.payment_method = method if method in ("cash", "qr") else "cash"
                invoice.status = "Chưa thanh toán"
                invoice.save()
            messages.success(
                request,
                "Đã tạo hóa đơn, ghi nhận kết quả BHYT và tính số tiền bệnh nhân cần thanh toán.",
            )
        else:
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, error)
    return redirect("invoice_list")


@login_required
@role_required("admin", "reception")
def invoice_mark_paid(request, pk):
    if request.method == "POST":
        with transaction.atomic():
            inv = get_object_or_404(Invoice.objects.select_for_update(), pk=pk)
            if inv.status != "Đã thanh toán":
                confirm_invoice_payment(inv, request.user)
        messages.success(request, "Đã xác nhận hóa đơn đã thanh toán.")
    else:
        get_object_or_404(Invoice, pk=pk)
    return redirect("invoice_list")


@login_required
@role_required("admin")
def invoice_delete(request, pk):
    get_object_or_404(Invoice, pk=pk).delete()
    messages.success(request, "Đã xóa hóa đơn.")
    return redirect("invoice_list")
