import json
import re
from datetime import datetime
from secrets import compare_digest

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch
from django.shortcuts import render, redirect
from django.utils import timezone

from ..decorators import role_required
from ..forms import PatientSelfForm
from ..models import Appointment, Prescription, Invoice, ClinicNotification

from .booking import _normalize_phone, _parse_booking_reference
from .payments import sepay_qr_url
from .notifications import (
    _create_patient_reminders, _notify_user, _record_appointment_activity,
    _restore_pre_link_booking_notifications,
)


def _patient_prescription_details(prescription):
    try:
        medicines = json.loads(prescription.medicines or "[]")
    except (json.JSONDecodeError, TypeError):
        medicines = []
    return {"obj": prescription, "meds": medicines if isinstance(medicines, list) else []}


@login_required
@role_required("patient")
def patient_home(request):
    patient = getattr(request.user, "patient_profile", None)
    if patient:
        _restore_pre_link_booking_notifications(patient)
        _create_patient_reminders(patient)
    verification_session_key = f"patient_history_verified_{request.user.pk}"
    history_verified = bool(
        patient
        and request.session.get(verification_session_key) == patient.pk
    )
    history_error = ""
    history_query = {
        "full_name": request.POST.get("full_name", patient.full_name if patient else ""),
        "phone": request.POST.get("phone", patient.phone if patient else ""),
        "dob": request.POST.get(
            "dob",
            patient.dob.strftime("%d/%m/%Y") if patient and patient.dob else "",
        ),
    }

    if request.method == "POST" and request.POST.get("action") == "search_history":
        history_verified = False
        request.session.pop(verification_session_key, None)
        name_matches = (
            " ".join(history_query["full_name"].split()).casefold()
            == " ".join((patient.full_name if patient else "").split()).casefold()
        )
        phone_matches = bool(patient and patient.phone) and (
            _normalize_phone(history_query["phone"]) == _normalize_phone(patient.phone)
        )
        try:
            submitted_dob = datetime.strptime(history_query["dob"], "%d/%m/%Y").date()
        except ValueError:
            submitted_dob = None
        dob_matches = bool(patient and patient.dob and submitted_dob == patient.dob)

        if not patient or not patient.dob:
            history_error = "Hồ sơ chưa có ngày sinh. Hãy cập nhật ngày sinh trong hồ sơ trước khi tra cứu."
        elif not (name_matches and phone_matches and dob_matches):
            history_error = "Thông tin chưa khớp hồ sơ tài khoản. Vui lòng kiểm tra họ tên, số điện thoại và ngày sinh."
        else:
            history_verified = True
            request.session[verification_session_key] = patient.pk

    today = timezone.localdate()
    active_statuses = ("Chờ xác nhận", "Đã xác nhận", "Đang khám")
    owned = Appointment.objects.filter(patient=patient) if patient else Appointment.objects.none()
    owned = owned.select_related("doctor", "department", "service")
    active_appointments = owned.filter(status__in=active_statuses).exclude(
        appt_date=today
    ).order_by("appt_date", "appt_time")
    today_appointments = owned.filter(appt_date=today).annotate(
        has_paid_invoice=Exists(Invoice.objects.filter(
            appointment_id=OuterRef("pk"), status="Đã thanh toán"
        ))
    ).prefetch_related(
        Prefetch("prescriptions", queryset=Prescription.objects.order_by("-pk"))
    )
    for appointment in today_appointments:
        appointment.prescription_details = [
            _patient_prescription_details(prescription)
            for prescription in appointment.prescriptions.all()
        ]
    owned_invoices = Invoice.objects.filter(appointment__in=owned).select_related(
        "appointment", "service"
    ).order_by("-id")
    unpaid_invoices = list(owned_invoices.filter(status="Chưa thanh toán"))
    for invoice in unpaid_invoices:
        invoice.payment_qr_url = sepay_qr_url(invoice)
    unpaid_appointment_ids = {invoice.appointment_id for invoice in unpaid_invoices}
    for appointment in today_appointments:
        appointment.has_unpaid_invoice = appointment.pk in unpaid_appointment_ids
        appointment.has_exam_result = appointment.status in ("Hoàn thành", "Đã khám")
    appts = list(
        owned.exclude(status__in=active_statuses).prefetch_related(
            Prefetch(
                "prescriptions",
                queryset=Prescription.objects.order_by("-created_at"),
                to_attr="patient_prescriptions",
            )
        ).order_by("-appt_date", "-appt_time")
        if patient and history_verified else []
    )
    for appointment in appts:
        appointment.has_unpaid_invoice = appointment.pk in unpaid_appointment_ids
        appointment.patient_history_diagnosis = appointment.diagnosis or next(
            (
                prescription.diagnosis
                for prescription in appointment.patient_prescriptions
                if prescription.diagnosis
            ),
            "",
        )
    rx_parsed = [
        _patient_prescription_details(prescription)
        for appointment in appts
        for prescription in appointment.patient_prescriptions
    ]
    invoices = owned_invoices.filter(status="Đã thanh toán") if history_verified else []

    return render(request, "app/patient_home.html", {
        "patient": patient, "appointments": appts, "rx_list": rx_parsed,
        "invoices": invoices, "history_verified": history_verified,
        "history_error": history_error, "history_query": history_query,
        "active_appointments": active_appointments,
        "today_appointments": today_appointments,
        "today_prescription_count": sum(len(visit.prescription_details) for visit in today_appointments),
        "unpaid_invoices": unpaid_invoices,
        "recent_notifications": ClinicNotification.objects.filter(
            recipient=request.user,
        )[:5],
    })


@login_required
@role_required("patient")
def patient_profile_save(request):
    patient = getattr(request.user, "patient_profile", None)
    if request.method == "POST" and patient:
        request.session.pop(f"patient_history_verified_{request.user.pk}", None)
        form = PatientSelfForm(request.POST, instance=patient)
        if form.is_valid():
            form.save()
            messages.success(request, "Đã cập nhật hồ sơ cá nhân.")
        else:
            messages.error(request, "Vui lòng kiểm tra lại thông tin.")
    return redirect("patient_home")


@login_required
@role_required("patient")
def patient_claim_booking(request):
    patient = getattr(request.user, "patient_profile", None)
    if request.method != "POST" or patient is None:
        return redirect("patient_home")

    reference = request.POST.get("booking_reference", "").strip()
    code = re.fullmatch(r"AT-([0-9]{4,19})(-[0-9]{4}-[0-9]{4}-[0-9]{4})?", reference.upper())
    public_reference = None if code else _parse_booking_reference(reference)
    if not code and public_reference is None:
        messages.error(request, "Link hoặc mã phiếu không hợp lệ. Hãy nhập mã liên kết hoặc dán link xác nhận từ phiếu đặt lịch.")
        return redirect("patient_home")

    with transaction.atomic():
        appointments = Appointment.objects.select_for_update().select_related("patient")
        if code:
            appointment = appointments.filter(pk=int(code[1])).first()
            if appointment:
                if code[2]:
                    if not compare_digest(appointment.legacy_booking_code, code[0]):
                        appointment = None
                elif str(appointment.public_reference) not in request.session.get("seen_booking_references", []):
                    messages.error(request, "Hãy mở hoặc dán link xác nhận để liên kết lịch trên trình duyệt này.")
                    return redirect("patient_home")
        else:
            appointment = appointments.filter(public_reference=public_reference).first()
        if appointment is None:
            messages.error(request, "Không tìm thấy lịch đặt có thể liên kết bằng mã này.")
        elif not _normalize_phone(request.POST.get("phone")) or (
            _normalize_phone(request.POST.get("phone"))
            != _normalize_phone(appointment.patient.phone)
        ):
            messages.error(request, "Số điện thoại không khớp với số đã khai báo khi đặt lịch.")
        elif patient.phone and (
            _normalize_phone(request.POST.get("phone")) != _normalize_phone(patient.phone)
        ):
            messages.error(request, "Số điện thoại không khớp với hồ sơ tài khoản bệnh nhân.")
        elif appointment.patient.user_id not in (None, request.user.id):
            messages.error(request, "Lịch này đã được liên kết với một tài khoản khác.")
        else:
            previous_patient_id = appointment.patient_id
            if appointment.patient_id != patient.pk:
                appointment.patient = patient
                appointment.save(update_fields=["patient"])
            if not patient.phone:
                patient.phone = request.POST.get("phone", "").strip()
                patient.save(update_fields=["phone"])
            if previous_patient_id != patient.pk:
                _record_appointment_activity(
                    request.user,
                    appointment,
                    "Liên kết lịch đặt",
                    "Bệnh nhân đã liên kết lịch đặt công khai vào tài khoản.",
                )
                _notify_user(
                    request.user, appointment, "Liên kết lịch thành công",
                    "Lượt khám đã được liên kết vào tài khoản của bạn.",
                )
            messages.success(request, "Đã liên kết lịch đặt. Bạn có thể theo dõi lượt khám và khoản cần thanh toán trong tài khoản.")

    return redirect("patient_home")


def patient_book_appointment(_request):
    return redirect("public_booking")
