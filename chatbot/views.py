import json
import unicodedata
import uuid

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from app.models import Department, Doctor, Service

from .availability import clinic_availability
from .models import ChatLog
from .utils import (
    rule_based_reply,
    gemini_reply,
    detect_natural_symptoms,
)


# =========================================================
# SAVE CHAT LOG
# =========================================================

def _save_log(session_id, user, sender, message):
    ChatLog.objects.create(
        session_id=session_id,
        user=user if user.is_authenticated else None,
        sender=sender,
        message=message,
    )


# =========================================================
# XÁC ĐỊNH CHUYÊN KHOA
# =========================================================

def _detect_specialties(message):
    """
    Xác định chuyên khoa dựa trên câu người dùng.

    Ví dụ:
        "Tôi đau họng và nuốt nước bọt hơi đau"
        => ["Họng"]

        "Tai tôi ù và nghe không rõ"
        => ["Tai"]

        "Mũi bị nghẹt và chảy nước"
        => ["Mũi"]
    """

    symptoms = detect_natural_symptoms(message)

    specialty_map = {
        # =========================
        # TAI
        # =========================
        "ù tai": "Tai",
        "giảm thính lực": "Tai",
        "đau tai": "Tai",
        "ngứa tai": "Tai",
        "đầy tai": "Tai",
        "chảy dịch tai": "Tai",
        "chảy mủ tai": "Tai",
        "chóng mặt": "Tai",

        # =========================
        # MŨI
        # =========================
        "nghẹt mũi": "Mũi",
        "chảy nước mũi": "Mũi",
        "hắt hơi": "Mũi",
        "ngứa mũi": "Mũi",
        "chảy máu cam": "Mũi",
        "mất khứu giác": "Mũi",
        "đau vùng trán": "Mũi",
        "đau gò má": "Mũi",
        "đau nhức mặt": "Mũi",

        # =========================
        # HỌNG
        # =========================
        "đau họng": "Họng",
        "rát họng": "Họng",
        "đau khi nuốt": "Họng",
        "khó nuốt": "Họng",
        "nuốt vướng": "Họng",
        "khàn tiếng": "Họng",
        "mất tiếng": "Họng",
        "ho": "Họng",
        "ho khan": "Họng",
        "ho có đờm": "Họng",
        "hôi miệng": "Họng",
        "nổi hạch cổ": "Họng",
        "khô họng": "Họng",
    }

    specialties = []

    for symptom in symptoms:

        specialty = specialty_map.get(symptom)

        if specialty and specialty not in specialties:
            specialties.append(specialty)

    return specialties


def _service_suggestions(specialties):
    suggestions = []
    for specialty in specialties:
        department = Department.objects.filter(name__iexact=specialty).first()
        if department is None:
            continue

        services = list(
            Service.objects.filter(department=department).order_by("name")
        )
        general_service = next(
            (service for service in services if "tổng quát" in service.name.lower()),
            None,
        )
        suggestions.extend(
            {
                "id": service.pk,
                "name": service.name,
                "price": service.price or None,
                "recommended": service.pk == general_service.pk if general_service else False,
            }
            for service in services
        )
    return suggestions


def _is_booking_request(message):
    text = " ".join(message.lower().split())
    negative_phrases = (
        "không muốn đặt lịch",
        "không cần đặt lịch",
        "chưa muốn đặt lịch",
        "chưa cần đặt lịch",
    )
    if any(phrase in text for phrase in negative_phrases):
        return False

    booking_phrases = (
        "đặt lịch",
        "đặt khám",
        "đăng ký khám",
        "hẹn khám",
        "muốn đi khám",
        "cho tôi lịch khám",
    )
    return any(phrase in text for phrase in booking_phrases)


def _normalize_clinic_text(value):
    value = (value or "").strip().lower().replace("đ", "d")
    value = unicodedata.normalize("NFD", value)
    return " ".join(
        "".join(char for char in value if unicodedata.category(char) != "Mn").split()
    )


def _clinic_information(message):
    normalized_message = _normalize_clinic_text(message)
    doctor_intent = any(term in normalized_message for term in (
        "bac si", "doi ngu", "lich kham", "gio kham", "ai kham",
    ))
    comparison_intent = any(term in normalized_message for term in ("so sanh", "khac nhau"))
    service_intent = any(term in normalized_message for term in (
        "dich vu", "gia ", "gia?", "chi phi", "noi soi", "tong quat",
    )) or (comparison_intent and not doctor_intent)
    if not service_intent and not doctor_intent:
        return None

    information = []
    replies = []
    if service_intent:
        services = list(
            Service.objects.select_related("department")
            .filter(department__isnull=False)
            .order_by("department__name", "name")
        )
        matched_services = [
            service for service in services
            if _normalize_clinic_text(service.name) in normalized_message
        ]
        if not matched_services:
            matched_services = [
                service for service in services
                if service.department
                and _normalize_clinic_text(service.department.name) in normalized_message
            ]
        if not matched_services:
            matched_services = services[:8]

        if matched_services:
            information.append({
                "type": "service",
                "items": [
                    {
                        "name": service.name,
                        "department": service.department.name,
                        "description": service.description or "Thông tin mô tả đang được cập nhật.",
                        "price": service.price or None,
                        "url": f"/dat-lich/?service={service.pk}",
                        "action": "Đặt dịch vụ",
                    }
                    for service in matched_services[:8]
                ],
            })
            replies.append(
                "Mình tra được thông tin dịch vụ trong danh mục của phòng khám. "
                "Bạn có thể so sánh chuyên khoa, mô tả và giá niêm yết bên dưới; "
                "giá thực tế có thể cần xác nhận với phòng khám."
            )
        else:
            replies.append("Hiện danh mục chưa có dữ liệu dịch vụ để mình so sánh.")

    if doctor_intent:
        doctors = list(
            Doctor.objects.select_related("department").order_by("full_name")
        )
        matched_doctors = [
            doctor for doctor in doctors
            if _normalize_clinic_text(doctor.full_name) in normalized_message
        ]
        if not matched_doctors:
            matched_doctors = [
                doctor for doctor in doctors
                if doctor.department
                and _normalize_clinic_text(doctor.department.name) in normalized_message
            ]
        if not matched_doctors:
            matched_doctors = doctors[:8]

        if matched_doctors:
            information.append({
                "type": "doctor",
                "items": [
                    {
                        "name": doctor.full_name,
                        "department": (
                            doctor.department.name
                            if doctor.department_id else "Chuyên khoa chưa cập nhật"
                        ),
                        "work_days": doctor.work_days or "Lịch làm việc đang cập nhật",
                        "work_hours": doctor.work_hours or "Giờ khám đang cập nhật",
                        "url": "/bac-si/",
                        "action": "Xem danh sách bác sĩ",
                    }
                    for doctor in matched_doctors[:8]
                ],
            })
            replies.append(
                "Thông tin bác sĩ và lịch làm việc dưới đây được lấy từ hồ sơ phòng khám. "
                "Đây là lịch làm việc khai báo; giờ còn trống cần kiểm tra theo ngày trong form đặt lịch."
            )
        else:
            replies.append("Hiện chưa có hồ sơ bác sĩ để mình tra cứu.")

    return {
        "reply": "\n\n".join(replies),
        "clinicInfo": information,
        "canBook": False,
        "suggestions": [],
        "serviceSuggestions": [],
        "mode": "clinic-info",
    }


# =========================================================
# CHAT MESSAGE
# =========================================================

@require_POST
def chat_message(request):

    # -----------------------------------------
    # Đọc JSON
    # -----------------------------------------

    try:

        data = json.loads(
            request.body.decode("utf-8")
        )

    except json.JSONDecodeError:

        return JsonResponse(
            {
                "error": "Dữ liệu không hợp lệ"
            },
            status=400,
        )

    # -----------------------------------------
    # Lấy message
    # -----------------------------------------

    raw_message = data.get("message")
    history = data.get("history", [])

    if not isinstance(raw_message, str) or not isinstance(history, list):
        return JsonResponse({"error": "Dữ liệu tin nhắn không hợp lệ."}, status=400)

    message = raw_message.strip()

    if not message:

        return JsonResponse(
            {
                "error": "Thiếu nội dung tin nhắn"
            },
            status=400,
        )

    if len(message) > 1000:
        return JsonResponse({"error": "Tin nhắn không được vượt quá 1000 ký tự."}, status=400)

    if len(history) > 8 or any(
        not isinstance(item, dict)
        or item.get("role") not in ("user", "assistant")
        or not isinstance(item.get("content"), str)
        for item in history
    ):
        return JsonResponse({"error": "Lịch sử hội thoại không hợp lệ."}, status=400)

    history = [{"role": item["role"], "content": item["content"][:1000]} for item in history]

    # -----------------------------------------
    # Session
    # -----------------------------------------

    session_id = request.session.get("chat_session_id")
    if session_id is None:
        session_id = f"guest-{uuid.uuid4()}"
        request.session["chat_session_id"] = session_id

    # Lưu câu hỏi người dùng
    if request.user.is_authenticated:
        _save_log(session_id, request.user, "user", message)

    # =====================================================
    # XÁC ĐỊNH CHUYÊN KHOA TỪ CÂU NGƯỜI DÙNG
    # =====================================================

    availability = clinic_availability(_normalize_clinic_text(message), _normalize_clinic_text)
    if availability is not None:
        if request.user.is_authenticated:
            _save_log(session_id, request.user, "bot", availability["reply"])
        return JsonResponse(availability)

    detected_specialties = _detect_specialties(message)

    if _is_booking_request(message):
        reply = (
            "Được, bạn có thể đặt lịch ngay tại form bên dưới. "
            "Bạn không cần mô tả triệu chứng với chatbot trước; "
            "nếu chưa rõ dịch vụ, hãy chọn khám tổng quát để bác sĩ tư vấn sau khi khám."
        )
        if request.user.is_authenticated:
            _save_log(session_id, request.user, "bot", reply)
        return JsonResponse({
            "reply": reply,
            "suggestions": detected_specialties,
            "serviceSuggestions": _service_suggestions(detected_specialties),
            "canBook": True,
            "mode": "booking",
        })

    clinic_info = _clinic_information(message)
    if clinic_info:
        if request.user.is_authenticated:
            _save_log(session_id, request.user, "bot", clinic_info["reply"])
        return JsonResponse(clinic_info)

    # =====================================================
    # GỌI GEMINI
    # =====================================================

    ai_text = gemini_reply(
        message,
        history,
    )

    # =====================================================
    # NẾU GEMINI HOẠT ĐỘNG
    # =====================================================

    if ai_text:

        # ---------------------------------------------
        # Nếu phát hiện chuyên khoa từ câu người dùng
        # ---------------------------------------------

        suggestions = detected_specialties

        # ---------------------------------------------
        # Nếu Gemini trả lời có nhắc chuyên khoa
        # nhưng detector chưa bắt được
        # ---------------------------------------------

        ai_lower = ai_text.lower()

        if not suggestions:

            if "nhóm khám: tai" in ai_lower:
                suggestions = ["Tai"]

            elif "nhóm khám: mũi" in ai_lower:
                suggestions = ["Mũi"]

            elif "nhóm khám: họng" in ai_lower:
                suggestions = ["Họng"]

            elif "chuyên khoa: tai" in ai_lower:
                suggestions = ["Tai"]

            elif "chuyên khoa: mũi" in ai_lower:
                suggestions = ["Mũi"]

            elif "chuyên khoa: họng" in ai_lower:
                suggestions = ["Họng"]

        # ---------------------------------------------
        # Có thể đặt lịch nếu xác định được chuyên khoa
        # ---------------------------------------------

        can_book = bool(suggestions)

        result = {
            "reply": ai_text,
            "suggestions": suggestions,
            "serviceSuggestions": _service_suggestions(suggestions),
            "canBook": can_book,
            "mode": "ai",
        }

    # =====================================================
    # NẾU GEMINI KHÔNG HOẠT ĐỘNG
    # =====================================================

    else:

        rb = rule_based_reply(message)

        result = {
            "reply": rb["reply"],
            "suggestions": rb["suggestions"],
            "serviceSuggestions": _service_suggestions(rb["suggestions"]),
            "canBook": rb["can_book"],
            "mode": "rule-based",
        }

    # =====================================================
    # LƯU CÂU TRẢ LỜI BOT
    # =====================================================

    if request.user.is_authenticated:
        _save_log(session_id, request.user, "bot", result["reply"])

    # =====================================================
    # TRẢ JSON CHO FRONTEND
    # =====================================================

    return JsonResponse(result)


# =========================================================
# BOOK APPOINTMENT
# =========================================================

@require_POST
def chat_book(_request):
    return JsonResponse(
        {
            "error": "Vui lòng hoàn tất form khai báo sức khỏe và đặt lịch trên website.",
            "booking_url": "/dat-lich/",
        },
        status=409,
    )
