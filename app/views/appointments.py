from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404

from ..decorators import role_required
from ..utils import get_role
from ..forms import AppointmentForm, ExamForm
from ..models import Department, Doctor, Appointment
from ..scheduling import available_slots

from .notifications import (
    _booking_confirmation_message, _notify_admins, _notify_appointment_doctor,
    _notify_appointment_patient, _notify_reception_exam_completed,
    _record_appointment_activity,
)


@login_required
@role_required("admin", "reception", "doctor")
def appointment_list(request):
    role = get_role(request.user)
    status = request.GET.get("status", "")
    appts = Appointment.objects.select_related("patient", "doctor", "department", "service").all()

    if role == "doctor":
        doctor = getattr(request.user, "doctor_profile", None)
        appts = appts.filter(doctor=doctor) if doctor else appts.none()
    if status:
        appts = appts.filter(status=status)

    context = {"appointments": appts, "status": status, "role": role}
    if role in ("admin", "reception"):
        context["form"] = AppointmentForm(allow_completion=role == "admin")
        context["all_departments"] = Department.objects.all().order_by("name")
        context["all_doctors"] = Doctor.objects.select_related("department").order_by("full_name")
        context["appointment_status_choices"] = (
            Appointment.STATUS_CHOICES
            if role == "admin"
            else [
                ("Chờ xác nhận", "Chờ xác nhận"),
                ("Đã xác nhận", "Đã xác nhận"),
                ("Đã hủy", "Đã hủy"),
            ]
        )
    return render(request, "app/appointments.html", context)


@login_required
@role_required("admin", "reception")
def appointment_create(request):
    if request.method == "POST":
        form = AppointmentForm(request.POST, allow_completion=get_role(request.user) == "admin")
        if form.is_valid():
            appt = None
            with transaction.atomic():
                doctor_id = form.cleaned_data["doctor"].pk if form.cleaned_data["doctor"] else None
                doctor = Doctor.objects.select_for_update().filter(pk=doctor_id).first() if doctor_id else None
                if doctor and form.cleaned_data["appt_time"] not in available_slots(
                    doctor, form.cleaned_data["appt_date"]
                ):
                    messages.error(request, "Khung giờ vừa được đặt hoặc không thuộc lịch làm việc của bác sĩ.")
                else:
                    appt = form.save(commit=False)
                    appt.source = "Lễ tân"
                    appt.save()
                    _record_appointment_activity(request.user, appt, "Tạo lịch khám", "Lịch được tạo bởi nhân viên.")
                    _notify_appointment_patient(
                        appt,
                        "Đã tiếp nhận lịch khám",
                        f"Phòng khám đã tạo lịch ngày {appt.appt_date:%d/%m/%Y} lúc {appt.appt_time:%H:%M}.",
                    )
                    _notify_admins(
                        "Lịch khám mới được tạo",
                        f"{appt.patient.full_name} được đặt lịch ngày "
                        f"{appt.appt_date:%d/%m/%Y} lúc {appt.appt_time:%H:%M}.",
                        appointment=appt,
                        exclude_user=request.user,
                    )
            if appt is None:
                return redirect("appointment_list")
            messages.success(request, "Đã tạo lịch khám.")
        else:
            messages.error(request, "Vui lòng kiểm tra lại thông tin.")
    return redirect("appointment_list")


@login_required
@role_required("admin", "reception")
def appointment_edit(request, pk):
    appt = get_object_or_404(Appointment, pk=pk)
    if request.method == "POST":
        role = get_role(request.user)
        original_status = appt.status
        original_date = appt.appt_date
        original_time = appt.appt_time
        original_doctor_id = appt.doctor_id
        original_department_id = appt.department_id
        original_service_id = appt.service_id
        original_symptom_note = appt.symptom_note
        form = AppointmentForm(
            request.POST,
            instance=appt,
            allow_completion=role == "admin",
        )
        if form.is_valid():
            requested_status = form.cleaned_data["status"]
            if role == "reception" and requested_status not in (
                original_status,
                "Đã xác nhận",
                "Đã hủy",
            ):
                messages.error(
                    request,
                    "Lễ tân chỉ có thể xác nhận hoặc hủy lịch.",
                )
                return redirect("appointment_list")
            saved = False
            with transaction.atomic():
                doctor_id = form.cleaned_data["doctor"].pk if form.cleaned_data["doctor"] else None
                doctor = Doctor.objects.select_for_update().filter(pk=doctor_id).first() if doctor_id else None
                if doctor and form.cleaned_data["appt_time"] not in available_slots(
                    doctor,
                    form.cleaned_data["appt_date"],
                    exclude_appointment_id=appt.pk,
                ):
                    messages.error(request, "Khung giờ vừa được đặt hoặc không thuộc lịch làm việc của bác sĩ.")
                else:
                    updated_appointment = form.save()
                    changes = []
                    if updated_appointment.appt_date != original_date or updated_appointment.appt_time != original_time:
                        changes.append(
                            f"Đổi lịch từ {original_date:%d/%m/%Y} {original_time:%H:%M} "
                            f"sang {updated_appointment.appt_date:%d/%m/%Y} {updated_appointment.appt_time:%H:%M}"
                        )
                    if updated_appointment.doctor_id != original_doctor_id:
                        changes.append("Đã thay đổi bác sĩ phụ trách.")
                    if updated_appointment.department_id != original_department_id:
                        changes.append("Đã thay đổi chuyên khoa.")
                    if updated_appointment.service_id != original_service_id:
                        changes.append("Đã thay đổi dịch vụ.")
                    if updated_appointment.symptom_note != original_symptom_note:
                        changes.append("Đã cập nhật ghi chú/triệu chứng.")
                    if updated_appointment.status != original_status:
                        changes.append(f"Trạng thái: {original_status} → {updated_appointment.status}.")
                    confirmed = updated_appointment.status == "Đã xác nhận" and original_status != updated_appointment.status
                    moved = updated_appointment.appt_date != original_date or updated_appointment.appt_time != original_time
                    if changes:
                        _record_appointment_activity(request.user, updated_appointment, "Cập nhật lịch khám", " ".join(changes))
                        if moved or not confirmed:
                            _notify_appointment_patient(
                                updated_appointment,
                                "Lịch khám đã được đổi" if moved else "Lịch khám đã được cập nhật",
                                " ".join(changes),
                            )
                        if (
                            updated_appointment.status != original_status
                            or updated_appointment.appt_date != original_date
                            or updated_appointment.appt_time != original_time
                            or updated_appointment.doctor_id != original_doctor_id
                        ):
                            title = (
                                "Lịch khám đã bị hủy"
                                if updated_appointment.status == "Đã hủy"
                                and original_status != "Đã hủy"
                                else "Lịch khám đã được thay đổi"
                            )
                            _notify_admins(
                                title,
                                f"{updated_appointment.patient.full_name}: "
                                + " ".join(changes),
                                appointment=updated_appointment,
                                exclude_user=request.user,
                            )
                    if confirmed:
                        _notify_appointment_patient(
                            updated_appointment, "Lịch khám đã được xác nhận",
                            _booking_confirmation_message(
                                f"{updated_appointment.appt_date:%d/%m/%Y} lúc {updated_appointment.appt_time:%H:%M}"
                            ),
                        )
                        _notify_appointment_doctor(
                            updated_appointment,
                            "Lịch khám đã được xác nhận",
                            f"Lịch khám của bệnh nhân {updated_appointment.patient.full_name} "
                            f"ngày {updated_appointment.appt_date:%d/%m/%Y} "
                            f"lúc {updated_appointment.appt_time:%H:%M} đã được xác nhận.",
                        )
                    saved = True
            if not saved:
                return redirect("appointment_list")
            messages.success(request, "Đã cập nhật lịch khám.")
        else:
            messages.error(request, f"Không thể cập nhật lịch: {form.errors.as_text()}")
    return redirect("appointment_list")


@login_required
@role_required("admin", "reception")
def appointment_status_update(request, pk):
    if request.method != "POST":
        return redirect("appointment_list")

    with transaction.atomic():
        appointment = get_object_or_404(
            Appointment.objects.select_for_update(),
            pk=pk,
        )
        new_status = request.POST.get("status", "")
        role = get_role(request.user)
        allowed_statuses = {"Đã xác nhận", "Đã hủy"} if role == "reception" else {
            value for value, _label in Appointment.STATUS_CHOICES
        }

        if new_status not in allowed_statuses:
            messages.error(request, "Bạn không có quyền chuyển lịch sang trạng thái này.")
        else:
            previous_status = appointment.status
            appointment.status = new_status
            appointment.save(update_fields=["status"])
            if new_status != previous_status:
                _record_appointment_activity(
                    request.user,
                    appointment,
                    "Cập nhật trạng thái",
                    f"{previous_status} → {new_status}.",
                )
                _notify_appointment_patient(
                    appointment,
                    "Lịch khám đã được xác nhận" if new_status == "Đã xác nhận" else "Trạng thái lịch khám đã thay đổi",
                    _booking_confirmation_message(f"{appointment.appt_date:%d/%m/%Y} lúc {appointment.appt_time:%H:%M}")
                    if new_status == "Đã xác nhận" else f"Lịch khám của bạn đã được cập nhật thành: {new_status}.",
                )
                if new_status == "Đã xác nhận":
                    _notify_appointment_doctor(
                        appointment,
                        "Lịch khám đã được xác nhận",
                        f"Lịch khám của bệnh nhân {appointment.patient.full_name} "
                        f"ngày {appointment.appt_date:%d/%m/%Y} "
                        f"lúc {appointment.appt_time:%H:%M} đã được xác nhận.",
                    )
                elif new_status == "Đã hủy":
                    _notify_admins(
                        "Lịch khám đã bị hủy",
                        f"Lịch của {appointment.patient.full_name} ngày "
                        f"{appointment.appt_date:%d/%m/%Y} lúc "
                        f"{appointment.appt_time:%H:%M} đã bị hủy.",
                        appointment=appointment,
                        exclude_user=request.user,
                    )
            messages.success(request, "Đã lưu trạng thái lịch khám.")
    return redirect("appointment_list")


@login_required
@role_required("doctor")
def appointment_exam(request, pk):
    appt = get_object_or_404(Appointment, pk=pk)
    doctor = getattr(request.user, "doctor_profile", None)
    if doctor is None or appt.doctor_id != doctor.id:
        messages.error(request, "Bạn không có quyền với lịch khám này.")
        return redirect("appointment_list")
    if request.method == "POST":
        previous_status = appt.status
        form = ExamForm(request.POST, instance=appt)
        if form.is_valid():
            with transaction.atomic():
                updated_appointment = form.save()
                _record_appointment_activity(
                    request.user,
                    updated_appointment,
                    "Cập nhật kết quả khám",
                    f"Trạng thái: {previous_status} → {updated_appointment.status}.",
                )
                if updated_appointment.status != previous_status:
                    _notify_appointment_patient(
                        updated_appointment,
                        "Kết quả khám đã được cập nhật",
                        f"Bác sĩ đã cập nhật lịch khám của bạn thành: {updated_appointment.status}.",
                    )
                if updated_appointment.status == "Hoàn thành":
                    _notify_reception_exam_completed(updated_appointment)
            messages.success(request, "Đã lưu kết quả khám bệnh.")
        else:
            messages.error(request, "Không thể lưu kết quả. Bác sĩ không được xác nhận lịch; hãy để lễ tân xác nhận trước.")
    return redirect("appointment_list")


@login_required
@role_required("admin")
def appointment_delete(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    _record_appointment_activity(
        request.user,
        appointment,
        "Xóa lịch khám",
        f"Lịch của {appointment.patient.full_name} ngày {appointment.appt_date:%d/%m/%Y} đã bị xóa.",
    )
    appointment.delete()
    messages.success(request, "Đã xóa lịch khám.")
    return redirect("appointment_list")
