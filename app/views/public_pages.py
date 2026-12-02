import unicodedata

from django.shortcuts import render

from ..models import Department, Doctor, Service


def home(request):
    """Trang chủ công khai. Người đã đăng nhập vẫn có thể quay lại trang chủ."""
    catalog = Service.objects.select_related("department").filter(
        department__isnull=False
    ).order_by("name", "pk")
    featured = {}
    for service in catalog:
        featured.setdefault(service.department_id, service)
        if len(featured) == 3:
            break
    doctors = Doctor.objects.select_related("department", "user").order_by("full_name")[:6]
    return render(request, "app/home.html", {
        "services": featured.values(),
        "doctors": doctors,
    })


def about(request):
    return render(request, "app/about.html", {"heading": "Giới thiệu phòng khám An Tâm", "intro": "Tìm hiểu về định hướng, dịch vụ và trải nghiệm mà An Tâm xây dựng cho người bệnh."})


def public_services(request):
    services = Service.objects.select_related("department").filter(
        department__isnull=False
    ).order_by("department__name", "name")
    departments = Department.objects.order_by("name")
    return render(request, "app/public_services.html", {"services": services, "departments": departments, "heading": "Dịch vụ Tai Mũi Họng", "intro": "Khám, tư vấn và điều trị với quy trình thuận tiện cho người bệnh."})


def public_doctors(request):
    doctors = Doctor.objects.select_related("department", "user").order_by("full_name")
    return render(request, "app/public_doctors.html", {"doctors": doctors, "heading": "Đội ngũ bác sĩ", "intro": "Tìm hiểu bác sĩ và lịch khám được quản lý trong hệ thống An Tâm."})


def _normalize_search_text(value):
    value = (value or "").strip().lower().replace("đ", "d")
    value = unicodedata.normalize("NFD", value)
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    return " ".join(value.split())


def public_search(request):
    """Tìm kiếm bác sĩ, dịch vụ và chuyên khoa trên website công khai."""
    query = request.GET.get("q", "").strip()[:120]

    doctors = []
    services = []
    departments = []

    if query:
        normalized_query = _normalize_search_text(query)
        words = normalized_query.split()

        # Nhận diện từ khóa chỉ danh mục
        doctor_keywords = {
            "bac si", "bacsi", "doi ngu bac si",
            "cac bac si", "danh sach bac si",
        }
        service_keywords = {
            "dich vu", "dichvu", "cac dich vu",
            "danh sach dich vu",
        }
        department_keywords = {
            "chuyen khoa", "chuyenkhoa", "khoa",
            "cac chuyen khoa", "danh sach chuyen khoa",
        }

        is_doctor_category = normalized_query in doctor_keywords
        is_service_category = normalized_query in service_keywords
        is_department_category = normalized_query in department_keywords

        # Tìm bác sĩ
        doctor_queryset = (
            Doctor.objects
            .select_related("department")
            .order_by("full_name")
        )

        if is_doctor_category:
            doctors = list(doctor_queryset)
        else:
            for doctor in doctor_queryset:
                department_name = (
                    doctor.department.name
                    if doctor.department_id else ""
                )

                searchable_text = _normalize_search_text(
                    f"{doctor.full_name} {department_name} "
                    f"{doctor.work_days} {doctor.work_hours}"
                )

                # Cho phép tìm theo tên, khoa, ngày hoặc giờ làm việc
                if words and all(word in searchable_text for word in words):
                    doctors.append(doctor)

        # Tìm dịch vụ
        service_queryset = (
            Service.objects
            .select_related("department")
            .order_by("name")
        )

        if is_service_category:
            services = list(service_queryset)
        else:
            for service in service_queryset:
                department_name = (
                    service.department.name
                    if service.department_id else ""
                )

                searchable_text = _normalize_search_text(
                    f"{service.name} {service.description or ''} "
                    f"{department_name}"
                )

                if words and all(word in searchable_text for word in words):
                    services.append(service)

        # Tìm chuyên khoa
        department_queryset = Department.objects.order_by("name")

        if is_department_category:
            departments = list(department_queryset)
        else:
            for department in department_queryset:
                searchable_text = _normalize_search_text(
                    f"{department.name} {department.description or ''}"
                )

                if words and all(word in searchable_text for word in words):
                    departments.append(department)

    return render(
        request,
        "app/search_results.html",
        {
            "query": query,
            "doctors": doctors,
            "services": services,
            "departments": departments,
            "has_query": bool(query),
        },
    )


def reviews(request):
    return render(request, "app/reviews.html", {"heading": "Đánh giá khách hàng", "intro": "Những cảm nhận trên giao diện mẫu; về sau có thể kết nối với đánh giá thực tế từ bệnh nhân."})


def news(request):
    return render(request, "app/news.html", {"heading": "Tin tức & kiến thức", "intro": "Các nội dung tham khảo về chăm sóc sức khỏe Tai Mũi Họng."})


def contact(request):
    return render(request, "app/contact.html", {"heading": "Liên hệ phòng khám", "intro": "Thông tin liên hệ và đường dẫn đặt lịch trực tuyến của An Tâm."})


def public_chat(request):
    return render(request, "app/public_chat.html", {
        "heading": "Trợ lý AI Tai Mũi Họng",
        "intro": "Trao đổi sơ bộ về triệu chứng và thông tin khám. Không cần đăng nhập; chatbot không thay thế chẩn đoán của bác sĩ.",
    })
