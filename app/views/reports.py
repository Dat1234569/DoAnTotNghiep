import json
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Q
from django.shortcuts import render, redirect
from django.utils import timezone

from ..decorators import role_required
from ..utils import get_role
from ..models import Doctor, Patient, Appointment, Invoice, Medicine

from .medicine_stock import _sync_admin_medicine_alerts


def _monthly_paid_revenue(year, month):
    month_start = timezone.make_aware(datetime(year, month, 1))
    if month == 12:
        next_month_start = timezone.make_aware(datetime(year + 1, 1, 1))
    else:
        next_month_start = timezone.make_aware(datetime(year, month + 1, 1))

    return Invoice.objects.filter(status="Đã thanh toán").filter(
        Q(paid_at__gte=month_start, paid_at__lt=next_month_start)
        | Q(
            paid_at__isnull=True,
            created_at__gte=month_start,
            created_at__lt=next_month_start,
        )
    ).aggregate(s=Sum("amount"))["s"] or 0


def _new_patients_this_month(today):
    month_start = timezone.make_aware(datetime(today.year, today.month, 1))
    if today.month == 12:
        next_month_start = timezone.make_aware(datetime(today.year + 1, 1, 1))
    else:
        next_month_start = timezone.make_aware(datetime(today.year, today.month + 1, 1))

    return Patient.objects.filter(
        created_at__gte=month_start,
        created_at__lt=next_month_start,
    ).count()


@login_required
def dashboard(request):
    role = get_role(request.user)
    if role == "patient":
        return redirect("patient_home")
    if role not in ("admin", "reception", "doctor"):
        return redirect("login")

    today = timezone.localdate()
    appts = Appointment.objects.all()
    if role == "doctor":
        doctor = getattr(request.user, "doctor_profile", None)
        appts = appts.filter(doctor=doctor) if doctor else appts.none()

    context = {
        "total_patients": Patient.objects.count(),
        "total_doctors": Doctor.objects.count(),
        "today_appts": appts.filter(appt_date=today).count(),
        "pending_appts": appts.filter(status="Chờ xác nhận").count(),
        "online_bookings": appts.filter(source__in=["Bệnh nhân", "Chatbot AI"]).count(),
        "upcoming": appts.filter(appt_date__gte=today).order_by("appt_date", "appt_time")[:6],
        "by_specialty": appts.values("department__name").annotate(c=Count("id")).order_by("-c"),
        "due_soon": appts.filter(
            appt_date__range=(today, today + timedelta(days=1)),
            status="Đã xác nhận",
        ).select_related("patient", "doctor").order_by("appt_date", "appt_time")[:10],
    }
    if role in ("admin", "reception"):
        context["revenue_month"] = _monthly_paid_revenue(today.year, today.month)
    if role == "admin":
        _sync_admin_medicine_alerts()
    return render(request, "app/dashboard.html", context)


@login_required
@role_required("admin")
def reports(request):
    _sync_admin_medicine_alerts()
    today = timezone.localdate()
    months = []
    for i in range(5, -1, -1):
        m = today.month - i
        y = today.year
        while m <= 0:
            m += 12
            y -= 1
        months.append((y, m))

    month_labels = [f"{m:02d}/{y}" for y, m in months]
    visits_by_month = []
    revenue_by_month = []
    for y, m in months:
        visits_by_month.append(Appointment.objects.filter(appt_date__year=y, appt_date__month=m).count())
        revenue_by_month.append(_monthly_paid_revenue(y, m))

    total_patients = Patient.objects.count()
    new_patients_this_month = _new_patients_this_month(today)

    symptom_stats = list(
        Appointment.objects.exclude(department__isnull=True)
        .values("department__name").annotate(c=Count("id")).order_by("-c")
    )

    start_text = request.GET.get("start_date", "")
    end_text = request.GET.get("end_date", "")
    try:
        start_date = (
            datetime.strptime(
                start_text,
                "%d/%m/%Y" if "/" in start_text else "%Y-%m-%d",
            ).date()
            if start_text
            else today.replace(day=1)
        )
        end_date = (
            datetime.strptime(
                end_text,
                "%d/%m/%Y" if "/" in end_text else "%Y-%m-%d",
            ).date()
            if end_text
            else today
        )
    except ValueError:
        start_date = today.replace(day=1)
        end_date = today
        messages.error(request, "Khoảng ngày báo cáo không hợp lệ.")
    if start_date > end_date:
        start_date, end_date = end_date, start_date

    period_appointments = Appointment.objects.filter(appt_date__range=(start_date, end_date))
    period_invoices = Invoice.objects.filter(appointment__appt_date__range=(start_date, end_date))
    appointments_by_status = list(
        period_appointments.values("status").annotate(total=Count("id")).order_by("-total")
    )
    services_by_usage = list(
        period_appointments.filter(service__isnull=False)
        .values("service__name")
        .annotate(total=Count("id"))
        .order_by("-total", "service__name")
    )
    doctor_workload = list(
        period_appointments.filter(doctor__isnull=False)
        .values("doctor__full_name")
        .annotate(total=Count("id"))
        .order_by("-total", "doctor__full_name")[:10]
    )
    period_summary = {
        "appointments": period_appointments.count(),
        "completed": period_appointments.filter(status__in=("Hoàn thành", "Đã khám")).count(),
        "cancelled": period_appointments.filter(status="Đã hủy").count(),
        "paid_revenue": period_invoices.filter(status="Đã thanh toán").aggregate(total=Sum("amount"))["total"] or 0,
        "unpaid_invoices": period_invoices.filter(status="Chưa thanh toán").count(),
    }

    context = {
        "month_labels": json.dumps(month_labels),
        "visits_by_month": json.dumps(visits_by_month),
        "revenue_by_month": json.dumps(revenue_by_month),
        "total_patients": total_patients,
        "new_patients_this_month": new_patients_this_month,
        "symptom_labels": json.dumps([s["department__name"] for s in symptom_stats]),
        "symptom_data": json.dumps([s["c"] for s in symptom_stats]),
        "start_date": start_date.strftime("%d/%m/%Y"),
        "end_date": end_date.strftime("%d/%m/%Y"),
        "period_summary": period_summary,
        "appointments_by_status": appointments_by_status,
        "services_by_usage": services_by_usage,
        "doctor_workload": doctor_workload,
        "low_stock_medicines": Medicine.objects.filter(quantity__lte=5).order_by("quantity", "name")[:10],
    }
    return render(request, "app/reports.html", context)
