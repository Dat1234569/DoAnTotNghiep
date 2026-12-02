import re
from datetime import date, timedelta
from urllib.parse import urlencode

from django.urls import reverse
from django.utils import timezone

from app.models import Doctor
from app.scheduling import available_slots


def _requested_date(text, today):
    iso = re.search(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if iso:
        return date.fromisoformat(iso[0])
    numeric = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", text)
    if numeric:
        day, month, year = numeric.groups()
        return date(int(year) if year else today.year, int(month), int(day))
    for phrase, offset in (("ngay kia", 2), ("ngay mai", 1), ("hom nay", 0)):
        if re.search(rf"\b{phrase}\b", text):
            return today + timedelta(days=offset)
    return None


def clinic_availability(text, normalize):
    if not re.search(r"\b(gio trong|lich trong|gio ranh|con trong|con ranh|ranh)\b", text):
        return None
    if not re.search(r"\b(bac si|bs\.?|dat lich|kham|gio trong|lich trong|gio ranh)\b", text):
        return None

    result = {
        "mode": "availability", "clinicInfo": [], "canBook": False,
        "suggestions": [], "serviceSuggestions": [],
    }
    doctors = Doctor.objects.select_related("department").order_by("full_name")
    full_matches = []
    short_matches = []
    for doctor in doctors:
        name = re.sub(r"^(?:bs\.?|bac si)\s+", "", normalize(doctor.full_name))
        if not name:
            continue
        if re.search(rf"\b{re.escape(name)}\b", text):
            full_matches.append(doctor)
        elif re.search(rf"\b(?:bac si|bs\.?)\s+{re.escape(name.split()[-1])}\b", text):
            short_matches.append(doctor)
    matches = full_matches or short_matches
    if len(matches) != 1:
        result["reply"] = (
            "Mình tìm thấy nhiều bác sĩ có tên đó. Bạn nhập họ tên đầy đủ và ngày muốn khám nhé."
            if matches else "Bạn muốn xem giờ trống của bác sĩ nào? Ví dụ: “Ngày mai bác sĩ Hòa còn trống lúc nào?”"
        )
        return result

    doctor = matches[0]
    today = timezone.localdate()
    try:
        requested_day = _requested_date(text, today)
    except ValueError:
        result["reply"] = "Ngày khám không hợp lệ. Bạn nhập lại theo dạng ngày/tháng/năm nhé."
        return result
    if requested_day is None:
        result["reply"] = f"Bạn muốn xem giờ trống của {doctor.full_name} vào ngày nào? Hãy gửi tên bác sĩ kèm ngày khám, ví dụ “{doctor.full_name} còn trống ngày mai không?”"
        return result
    if requested_day < today:
        result["reply"] = "Ngày bạn chọn đã qua. Bạn có thể tra giờ trống từ hôm nay trở đi."
        return result

    slots = [slot.strftime("%H:%M") for slot in available_slots(doctor, requested_day)]
    date_label = requested_day.strftime("%d/%m/%Y")
    query = urlencode({"doctor": doctor.pk, "date": requested_day.isoformat()})
    result["reply"] = (
        f"Mình tìm thấy {len(slots)} khung giờ trống của {doctor.full_name} ngày {date_label}. "
        "Giờ được giữ khi bạn gửi yêu cầu đặt lịch thành công."
        if slots else f"{doctor.full_name} không còn khung giờ có thể đặt ngày {date_label}. Bạn có thể chọn ngày khác."
    )
    result["clinicInfo"] = [{
        "type": "availability",
        "items": [{
            "name": doctor.full_name,
            "department": doctor.department.name if doctor.department_id else "Chưa cập nhật",
            "date": date_label,
            "slots": slots,
            "url": f"{reverse('public_booking')}?{query}",
            "action": "Mở đặt lịch" if slots else "Chọn ngày khác",
        }],
    }]
    return result
