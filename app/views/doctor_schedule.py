from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from ..decorators import role_required
from ..forms import DoctorTimeOffForm
from ..models import Doctor, DoctorTimeOff
from ..scheduling import (
    MOVEABLE_APPOINTMENT_STATUSES, appointments_affected_by_time_off,
    time_off_replacement_slots,
)

from .notifications import (
    _notify_admins, _notify_appointment_doctor, _notify_appointment_patient,
    _record_appointment_activity,
)


@login_required
@role_required("admin", "reception")
def doctor_schedule(request):
    form = DoctorTimeOffForm(request.POST if request.method == "POST" else None, resolve_conflicts=True)
    affected = []
    options = {}
    if request.method == "POST":
        if form.is_valid():
            time_off = form.save(commit=False)
            time_off.created_by = request.user
            with transaction.atomic():
                time_off.doctor = Doctor.objects.select_for_update().get(pk=time_off.doctor_id)
                affected = appointments_affected_by_time_off(time_off, lock=True)
                resolving = request.POST.get("action") == "resolve"
                submitted = {key: request.POST[key] for key in request.POST if key.startswith("replacement_")}
                expected = {f"replacement_{appointment.pk}" for appointment in affected}
                can_move = all(appointment.status in MOVEABLE_APPOINTMENT_STATUSES for appointment in affected)
                if affected and can_move:
                    options = time_off_replacement_slots(time_off)
                if not can_move:
                    form.add_error(None, "Có lượt đang khám trong khoảng nghỉ. Hãy chờ lượt khám đó kết thúc rồi thử lại.")
                elif resolving and (
                    set(submitted) != expected
                    or len(set(submitted.values())) != len(affected)
                    or any(value not in options for value in submitted.values())
                ):
                    form.add_error(None, "Danh sách lịch hoặc giờ trống đã thay đổi, hoặc có giờ được chọn trùng. Hãy chọn lại giờ cho từng lượt.")
                elif resolving or not affected:
                    time_off.save()
                    for appointment in affected:
                        old_slot = f"{appointment.appt_date:%d/%m/%Y} lúc {appointment.appt_time:%H:%M}"
                        appointment.appt_date, appointment.appt_time = options[submitted[f"replacement_{appointment.pk}"]]
                        appointment.save(update_fields=["appt_date", "appt_time"])
                        new_slot = f"{appointment.appt_date:%d/%m/%Y} lúc {appointment.appt_time:%H:%M}"
                        details = f"Lịch khám với {time_off.doctor.full_name} được chuyển từ {old_slot} sang {new_slot} do bác sĩ nghỉ."
                        _record_appointment_activity(request.user, appointment, "Đổi lịch do bác sĩ nghỉ", details)
                        _notify_appointment_patient(appointment, "Lịch khám đã được đổi", details)
                        _notify_appointment_doctor(appointment, "Lịch khám đã được đổi", details)

                    period = (
                        f"{time_off.start_time:%H:%M}–{time_off.end_time:%H:%M}"
                        if time_off.start_time and time_off.end_time else "cả ngày"
                    )
                    details = f"{time_off.doctor.full_name} nghỉ ngày {time_off.date:%d/%m/%Y}, {period}."
                    if affected:
                        details += f" Đã đổi {len(affected)} lượt khám."
                    _record_appointment_activity(request.user, None, "Chặn lịch bác sĩ", details)
                    _notify_admins("Bác sĩ có lịch nghỉ mới", details, exclude_user=request.user)
                    messages.success(request, f"Đã lưu lịch nghỉ. Đã đổi {len(affected)} lượt khám." if affected
                                     else "Đã cập nhật thời gian bác sĩ không nhận lịch.")
                    return redirect("doctor_schedule")

    time_off_periods = DoctorTimeOff.objects.select_related("doctor", "created_by").filter(
        date__gte=timezone.localdate()
    )
    return render(request, "app/doctor_schedule.html", {
        "form": form,
        "affected_appointments": affected,
        "replacement_slots": options.items(),
        "can_resolve": bool(affected) and len(options) >= len(affected),
        "time_off_periods": time_off_periods,
    })


@login_required
@role_required("admin", "reception")
def doctor_time_off_delete(request, pk):
    if request.method == "POST":
        time_off = get_object_or_404(
            DoctorTimeOff.objects.select_related("doctor"),
            pk=pk,
        )
        details = f"Đã bỏ lịch nghỉ {time_off.doctor.full_name} ngày {time_off.date:%d/%m/%Y}."
        _record_appointment_activity(request.user, None, "Gỡ chặn lịch bác sĩ", details)
        _notify_admins(
            "Lịch nghỉ bác sĩ đã được gỡ",
            details,
            exclude_user=request.user,
        )
        time_off.delete()
        messages.success(request, "Đã xóa thời gian nghỉ của bác sĩ.")
    return redirect("doctor_schedule")
