import re
from datetime import date, datetime
from urllib.parse import urlsplit
from uuid import UUID

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_GET

from ..utils import get_role
from ..forms import PublicBookingForm
from ..models import Department, Doctor, Patient, Appointment, Service
from ..scheduling import available_slots

from .public_pages import _normalize_search_text
from .notifications import (
    _notify_appointment_patient, _notify_clinic_staff, _record_appointment_activity,
)


def _normalize_phone(phone):
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("84") and len(digits) == 11:
        return "0" + digits[2:]
    return digits


def _parse_booking_reference(value):
    value = (value or "").strip()
    try:
        return UUID(value)
    except (AttributeError, TypeError, ValueError):
        try:
            path = urlsplit(value).path
        except ValueError:
            return None
        match = re.fullmatch(r"/?dat-lich/xac-nhan/([0-9a-fA-F-]{36})/?", path)
        if match is None:
            return None
        try:
            return UUID(match.group(1))
        except ValueError:
            return None


def _find_existing_guest_patient(full_name, phone, dob):
    normalized_phone = _normalize_phone(phone)
    if len(normalized_phone) < 9:
        return None

    normalized_name = _normalize_search_text(full_name)
    candidates = Patient.objects.filter(
        phone__endswith=normalized_phone[-9:],
    ).exclude(phone="").order_by("id")
    for patient in candidates:
        if _normalize_phone(patient.phone) != normalized_phone:
            continue
        if _normalize_search_text(patient.full_name) != normalized_name:
            continue
        if dob and patient.dob and patient.dob != dob:
            continue
        return patient
    return None


def public_booking(request):
    """Public booking; account creation is not required."""
    service_param = request.GET.get("service", "").strip()
    selected_service = (
        Service.objects.select_related("department").filter(pk=service_param).first()
        if service_param.isdigit()
        else None
    )
    department_param = request.GET.get("department", "").strip()
    if selected_service and selected_service.department_id:
        selected_department = selected_service.department
    elif department_param.isdigit():
        selected_department = Department.objects.filter(pk=department_param).first()
    else:
        selected_department = (
            Department.objects.filter(name__iexact=department_param).first()
            if department_param
            else None
        )
    doctor_param = request.GET.get("doctor", "").strip()
    selected_doctor = (
        Doctor.objects.select_related("department").filter(pk=doctor_param).first()
        if doctor_param.isascii() and doctor_param.isdigit() and len(doctor_param) <= 10
        else None
    )
    if selected_doctor and selected_department and selected_doctor.department_id != selected_department.pk:
        selected_doctor = None
    if selected_doctor and not selected_department:
        selected_department = selected_doctor.department
    try:
        selected_date = date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        selected_date = None
    initial = {
        "department": selected_department, "service": selected_service,
        "doctor": selected_doctor, "appt_date": selected_date,
    }
    form = PublicBookingForm(request.POST or None, initial=initial)

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        appointment = None
        with transaction.atomic():
            doctor = Doctor.objects.select_for_update().get(pk=data["doctor"].pk)
            if data["appt_time"] not in available_slots(doctor, data["appt_date"]):
                form.add_error("appt_time", "Khung giờ vừa được người khác đặt. Vui lòng chọn giờ khác.")
            else:
                patient_user = (
                    request.user
                    if request.user.is_authenticated and get_role(request.user) == "patient"
                    else None
                )
                patient = (
                    getattr(patient_user, "patient_profile", None)
                    if patient_user
                    else None
                )

                if patient is None:
                    if patient_user is None:
                        patient = _find_existing_guest_patient(
                            data["full_name"], data["phone"], data["dob"]
                        )
                    if patient is None:
                        patient = Patient.objects.create(
                            user=patient_user,
                            full_name=data["full_name"],
                            dob=data["dob"],
                            gender=data["gender"],
                            phone=data["phone"],
                            email=data["email"],
                            allergies=data["allergies_at_booking"],
                            medical_history=data["medical_history_at_booking"],
                        )
                else:
                    patient.full_name = data["full_name"]
                    patient.dob = data["dob"]
                    patient.gender = data["gender"]
                    patient.phone = data["phone"]
                    patient.email = data["email"]
                    patient.save(update_fields=["full_name", "dob", "gender", "phone", "email"])

                appointment = Appointment.objects.create(
                    patient=patient,
                    doctor=doctor,
                    department=data["department"],
                    service=data["service"],
                    appt_date=data["appt_date"],
                    appt_time=data["appt_time"],
                    symptom_note=data["symptom_note"],
                    allergies_at_booking=data["allergies_at_booking"],
                    medical_history_at_booking=data["medical_history_at_booking"],
                    current_medications=data["current_medications"],
                    has_insurance=data["insurance_type"] == "insurance",
                    insurance_number=data["insurance_number"],
                    source="Bệnh nhân",
                    status="Chờ xác nhận",
                )
                _record_appointment_activity(
                    request.user,
                    appointment,
                    "Đặt lịch trực tuyến",
                    f"Nguồn: {appointment.source}; lịch đang chờ phòng khám xác nhận.",
                )
                _notify_clinic_staff(
                    appointment,
                    "Có lịch khám mới",
                    f"{patient.full_name} đã gửi yêu cầu đặt lịch ngày "
                    f"{appointment.appt_date:%d/%m/%Y} lúc {appointment.appt_time:%H:%M}.",
                )
                _notify_appointment_patient(
                    appointment,
                    "Đã nhận yêu cầu đặt lịch",
                    f"Yêu cầu khám ngày {appointment.appt_date:%d/%m/%Y} "
                    f"lúc {appointment.appt_time:%H:%M} đang chờ phòng khám xác nhận.",
                )

        if appointment is None:
            return render(request, "app/public_booking.html", {
                "form": form,
                "departments": Department.objects.order_by("name"),
                "services": Service.objects.select_related("department").filter(
                    department__isnull=False
                ).order_by("name"),
                "doctors": Doctor.objects.select_related("department").order_by("full_name"),
                "heading": "Đặt lịch khám",
                "intro": "Khai báo thông tin sức khỏe, chọn bác sĩ và khung giờ còn trống. Không cần đăng nhập.",
            })

        return redirect("public_booking_confirmation", public_reference=appointment.public_reference)

    return render(request, "app/public_booking.html", {
        "form": form,
        "departments": Department.objects.order_by("name"),
        "services": Service.objects.select_related("department").filter(
            department__isnull=False
        ).order_by("name"),
        "doctors": Doctor.objects.select_related("department").order_by("full_name"),
        "heading": "Đặt lịch khám",
        "intro": "Khai báo thông tin sức khỏe, chọn bác sĩ và khung giờ còn trống. Không cần đăng nhập.",
    })


@require_GET
def public_available_slots(request):
    doctor_id = request.GET.get("doctor")
    date_text = request.GET.get("date")
    if not doctor_id or not date_text:
        return JsonResponse({"error": "Vui lòng chọn bác sĩ và ngày khám."}, status=400)

    try:
        appt_date = datetime.strptime(date_text, "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "Ngày khám không hợp lệ."}, status=400)

    doctor = get_object_or_404(Doctor, pk=doctor_id)
    return JsonResponse({"slots": [slot.strftime("%H:%M") for slot in available_slots(doctor, appt_date)]})


def public_booking_confirmation(request, public_reference):
    appointment = get_object_or_404(
        Appointment.objects.select_related("patient", "doctor", "department", "service"),
        public_reference=public_reference,
    )
    reference = str(appointment.public_reference)
    seen = request.session.get("seen_booking_references", [])
    if reference not in seen:
        request.session["seen_booking_references"] = [*seen[-19:], reference]
    response = render(request, "app/booking_confirmation.html", {
        "appointment": appointment,
        "confirmation_link": request.build_absolute_uri(request.path),
        "heading": "Phiếu tiếp nhận đặt lịch",
        "intro": "Yêu cầu của bạn đã được ghi nhận. Phòng khám sẽ xác nhận lịch hẹn; trạng thái hiện tại chưa phải xác nhận khám cuối cùng.",
    })
    response["Cache-Control"] = "private, no-store"
    return response
