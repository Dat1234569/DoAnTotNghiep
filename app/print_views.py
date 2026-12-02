import json

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import Appointment, AppointmentActivity, Invoice, Prescription
from .utils import get_role


def _visible_documents(request, documents, *, staff_roles, appointment_path, allow_doctor=False, allow_today=False):
    role = get_role(request.user)
    if role in staff_roles:
        return documents
    if role == "doctor" and allow_doctor:
        return documents.filter(**{f"{appointment_path}doctor__user": request.user})
    if role == "patient":
        patient = getattr(request.user, "patient_profile", None)
        if patient:
            owned = documents.filter(**{f"{appointment_path}patient": patient})
            if request.session.get(f"patient_history_verified_{request.user.pk}") == patient.pk:
                return owned
            if allow_today:
                return owned.filter(**{f"{appointment_path}appt_date": timezone.localdate()})
    raise Http404


@never_cache
@login_required
@require_safe
def exam_print(request, pk):
    appointments = _visible_documents(
        request, Appointment.objects.select_related("patient", "doctor", "department"),
        staff_roles=("admin",), appointment_path="", allow_doctor=True, allow_today=True,
    )
    appointment = get_object_or_404(appointments, pk=pk, status__in=("Đã khám", "Hoàn thành"))
    diagnosis = appointment.diagnosis or (
        appointment.prescriptions.exclude(diagnosis="").order_by("-created_at", "-pk")
        .values_list("diagnosis", flat=True).first()
    )
    return render(request, "app/print_document.html", {
        "title": "Phiếu kết quả khám", "kind": "exam", "number": appointment.pk,
        "appointment": appointment, "diagnosis": diagnosis,
    })


@never_cache
@login_required
@require_safe
def prescription_print(request, pk):
    prescriptions = _visible_documents(
        request, Prescription.objects.select_related("appointment__patient", "appointment__doctor"),
        staff_roles=("admin", "reception"), appointment_path="appointment__",
        allow_doctor=True, allow_today=True,
    )
    prescription = get_object_or_404(prescriptions, pk=pk)
    try:
        medicines = json.loads(prescription.medicines or "[]")
    except (json.JSONDecodeError, TypeError):
        medicines = []
    if not isinstance(medicines, list):
        medicines = []
    return render(request, "app/print_document.html", {
        "title": "Đơn thuốc", "kind": "prescription", "number": prescription.pk,
        "appointment": prescription.appointment, "prescription": prescription,
        "medicines": [medicine for medicine in medicines if isinstance(medicine, dict)],
    })


@never_cache
@login_required
@require_safe
def receipt_print(request, pk):
    invoices = _visible_documents(
        request, Invoice.objects.select_related("appointment__patient", "appointment__doctor", "service"),
        staff_roles=("admin", "reception"), appointment_path="appointment__",
    )
    invoice = get_object_or_404(invoices, pk=pk, status="Đã thanh toán")
    activity = AppointmentActivity.objects.filter(
        appointment=invoice.appointment, action="Xác nhận thanh toán",
        details=f"Hóa đơn #{invoice.pk} đã được thanh toán.",
    ).select_related("actor").order_by("created_at", "pk").first()
    return render(request, "app/print_document.html", {
        "title": "Phiếu thu", "kind": "receipt", "number": invoice.pk,
        "appointment": invoice.appointment, "invoice": invoice,
        "gross_amount": invoice.service_amount + invoice.medicine_amount,
        "collector": activity.actor if activity else None,
    })
