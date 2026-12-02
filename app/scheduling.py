import re
from datetime import datetime, timedelta

from django.utils import timezone

from .models import Appointment


SLOT_DURATION = timedelta(minutes=30)
UNAVAILABLE_STATUSES = ["Đã hủy", "Không đến"]
MOVEABLE_APPOINTMENT_STATUSES = ("Chờ xác nhận", "Đã xác nhận")


def overlaps_time_off(slot, start_time, end_time):
    if start_time is None or end_time is None:
        return True
    return slot < end_time and datetime.combine(datetime.min.date(), slot) + SLOT_DURATION > (
        datetime.combine(datetime.min.date(), start_time)
    )


def appointments_affected_by_time_off(time_off, *, lock=False):
    appointments = Appointment.objects.filter(
        doctor=time_off.doctor, appt_date=time_off.date,
        status__in=(*MOVEABLE_APPOINTMENT_STATUSES, "Đang khám"),
    ).order_by("appt_time", "pk").prefetch_related("patient", "patient__user")
    if lock:
        appointments = appointments.select_for_update()
    return [
        appointment for appointment in appointments
        if overlaps_time_off(appointment.appt_time, time_off.start_time, time_off.end_time)
    ]


def time_off_replacement_slots(time_off):
    """Offer open slots for the same doctor on the leave date and the next 14 days."""
    slots = {}
    for offset in range(15):
        date = time_off.date + timedelta(days=offset)
        for slot in available_slots(time_off.doctor, date):
            if offset == 0 and overlaps_time_off(slot, time_off.start_time, time_off.end_time):
                continue
            slots[f"{date:%Y-%m-%d}T{slot:%H:%M}"] = (date, slot)
    return slots


def scheduled_slots(doctor, appt_date):
    weekday_tokens = {f"T{appt_date.weekday() + 2}" if appt_date.weekday() < 6 else "CN"}
    work_days = (doctor.work_days or "").upper()
    day_tokens = set(re.findall(r"CN|T[2-7]", work_days))
    for first, last in re.findall(r"T([2-7])\s*-\s*T([2-7])", work_days):
        start, end = int(first), int(last)
        day_tokens.update(f"T{day}" for day in range(min(start, end), max(start, end) + 1))
    if not weekday_tokens.intersection(day_tokens):
        return []

    time_ranges = re.findall(
        r"(\d{1,2}:\d{2})\s*[-–]\s*(\d{1,2}:\d{2})",
        doctor.work_hours or "",
    )
    slots = []
    now = timezone.localtime()
    current_time = now.time().replace(tzinfo=None)

    for start_text, end_text in time_ranges:
        try:
            start = datetime.strptime(start_text, "%H:%M")
            end = datetime.strptime(end_text, "%H:%M")
        except ValueError:
            continue
        slot = start
        while slot + SLOT_DURATION <= end:
            slot_time = slot.time()
            if appt_date > now.date() or slot_time > current_time:
                slots.append(slot_time)
            slot += SLOT_DURATION

    return sorted(set(slots))


def available_slots(doctor, appt_date, exclude_appointment_id=None):
    slots = scheduled_slots(doctor, appt_date)
    if not slots:
        return []

    time_off_periods = list(
        doctor.time_off_periods.filter(date=appt_date).values_list("start_time", "end_time")
    )
    slots = [
        slot for slot in slots
        if not any(
            overlaps_time_off(slot, start_time, end_time)
            for start_time, end_time in time_off_periods
        )
    ]
    if not slots:
        return []

    appointments = Appointment.objects.filter(
        doctor=doctor,
        appt_date=appt_date,
    ).exclude(status__in=UNAVAILABLE_STATUSES)
    if exclude_appointment_id is not None:
        appointments = appointments.exclude(pk=exclude_appointment_id)
    booked_times = set(appointments.values_list("appt_time", flat=True))
    return [slot for slot in slots if slot not in booked_times]
