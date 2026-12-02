import re
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import OuterRef, Q, Subquery
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from ..decorators import role_required
from ..utils import get_role
from ..models import Appointment, AppointmentActivity, ClinicNotification


def _record_appointment_activity(actor, appointment, action, details=""):
    return AppointmentActivity.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        appointment=appointment,
        action=action,
        details=details,
    )


def _notify_user(user, appointment, title, message, dedupe_key=None):
    if user is None:
        return None
    if dedupe_key:
        notification, _created = ClinicNotification.objects.get_or_create(
            dedupe_key=dedupe_key,
            defaults={
                "recipient": user,
                "appointment": appointment,
                "title": title,
                "message": message,
            },
        )
        return notification
    return ClinicNotification.objects.create(
        recipient=user, appointment=appointment, title=title, message=message
    )


def _notify_appointment_patient(appointment, title, message):
    patient_user = appointment.patient.user
    if patient_user:
        _notify_user(patient_user, appointment, title, message)


def _booking_confirmation_message(slot):
    return f"Lịch khám ngày {slot} đã được lễ tân xác nhận."


def _restore_pre_link_booking_notifications(patient):
    link = AppointmentActivity.objects.filter(
        appointment_id=OuterRef("appointment_id"), actor=patient.user,
        action="Liên kết lịch đặt",
    ).order_by("created_at", "pk")
    activities = AppointmentActivity.objects.filter(appointment__patient=patient).filter(
        Q(action="Đổi lịch do bác sĩ nghỉ")
        | Q(action="Cập nhật lịch khám", details__startswith="Đổi lịch từ ")
        | Q(action__in=("Cập nhật lịch khám", "Cập nhật trạng thái"), details__contains="→ Đã xác nhận.")
    ).annotate(linked_at=Subquery(link.values("created_at")[:1])).filter(
        linked_at__isnull=False
    ).select_related("appointment").order_by("-created_at", "-pk")
    slots = {}
    pending = []
    for activity in activities:
        appointment = activity.appointment
        current_slot = slots.get(appointment.pk, f"{appointment.appt_date:%d/%m/%Y} lúc {appointment.appt_time:%H:%M}")
        # A move records its previous slot, so walking backward recovers the slot at confirmation.
        move = re.search(r"(?:chuyển|Đổi lịch) từ (\d{2}/\d{2}/\d{4})(?: lúc)? (\d{2}:\d{2}) sang ", activity.details)
        if activity.created_at < activity.linked_at:
            if move:
                pending.append((activity, "move", "Lịch khám đã được đổi", activity.details))
            if "→ Đã xác nhận." in activity.details:
                pending.append((activity, "confirm", "Lịch khám đã được xác nhận", _booking_confirmation_message(current_slot)))
        if move:
            slots[appointment.pk] = f"{move[1]} lúc {move[2]}"

    for activity, event, title, message in reversed(pending):
        _notify_user(
            patient.user, activity.appointment, title, message,
            dedupe_key=f"booking-before-link:{activity.pk}:{patient.user_id}:{event}",
        )


def _notify_appointment_doctor(appointment, title, message):
    doctor_user = appointment.doctor.user if appointment.doctor else None
    if doctor_user:
        _notify_user(doctor_user, appointment, title, message)


def _notify_reception_exam_completed(appointment):
    receptionists = User.objects.filter(profile__role="reception", is_active=True)
    for receptionist in receptionists:
        _notify_user(
            receptionist, appointment, "Lượt khám đã hoàn thành",
            f"Bác sĩ đã khám xong cho bệnh nhân {appointment.patient.full_name}, "
            f"lượt ngày {appointment.appt_date:%d/%m/%Y} lúc {appointment.appt_time:%H:%M}. "
            "Có thể lập hóa đơn và hỗ trợ thanh toán.",
            dedupe_key=f"exam-completed:{appointment.pk}:{receptionist.pk}",
        )


def _notify_clinic_staff(appointment, title, message):
    staff_users = User.objects.filter(
        profile__role__in=("admin", "reception"),
    ).distinct()
    ClinicNotification.objects.bulk_create([
        ClinicNotification(
            recipient=user,
            appointment=appointment,
            title=title,
            message=message,
        )
        for user in staff_users
    ])


def _notify_admins(title, message, appointment=None, exclude_user=None):
    admins = User.objects.filter(profile__role="admin")
    if exclude_user is not None:
        admins = admins.exclude(pk=exclude_user.pk)
    ClinicNotification.objects.bulk_create([
        ClinicNotification(
            recipient=admin,
            appointment=appointment,
            title=title,
            message=message,
        )
        for admin in admins
    ])


def _create_patient_reminders(patient):
    now = timezone.localtime()
    end = now + timedelta(hours=24)
    appointments = Appointment.objects.filter(
        patient=patient,
        status="Đã xác nhận",
        appt_date__range=(now.date(), end.date()),
    )
    for appointment in appointments:
        appointment_datetime = timezone.make_aware(
            datetime.combine(appointment.appt_date, appointment.appt_time),
            timezone.get_current_timezone(),
        )
        if now < appointment_datetime <= end:
            _notify_user(
                patient.user,
                appointment,
                "Nhắc lịch khám trong 24 giờ tới",
                f"Bạn có lịch khám ngày {appointment.appt_date:%d/%m/%Y} lúc "
                f"{appointment.appt_time:%H:%M}.",
                dedupe_key=f"appointment-reminder:{appointment.pk}:{appointment.appt_date.isoformat()}",
            )


@login_required
@role_required("admin")
def activity_log(request):
    activities = AppointmentActivity.objects.select_related(
        "actor",
        "appointment",
        "appointment__patient",
    )[:300]
    return render(request, "app/activity_log.html", {"activities": activities})


@login_required
@role_required("admin", "reception", "doctor", "patient")
def notification_list(request):
    if request.method == "POST":
        if request.POST.get("action") == "mark_all_read":
            ClinicNotification.objects.filter(
                recipient=request.user,
                read_at__isnull=True,
            ).update(read_at=timezone.now())
            messages.success(request, "Đã đánh dấu tất cả thông báo là đã đọc.")
        else:
            notification = get_object_or_404(
                ClinicNotification,
                pk=request.POST.get("notification_id"),
                recipient=request.user,
            )
            if notification.read_at is None:
                notification.read_at = timezone.now()
                notification.save(update_fields=["read_at"])
        return redirect("notification_list")

    role = get_role(request.user)
    if role == "patient":
        patient = getattr(request.user, "patient_profile", None)
        if patient:
            _restore_pre_link_booking_notifications(patient)
    notifications = ClinicNotification.objects.filter(recipient=request.user).select_related(
        "appointment",
        "appointment__patient",
    )
    template_name = (
        "app/patient_notifications.html"
        if role == "patient"
        else "app/notifications.html"
    )
    return render(request, template_name, {
        "notifications": notifications[:100],
        "unread_count": notifications.filter(read_at__isnull=True).count(),
    })
