from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from ..decorators import role_required
from ..utils import get_role
from ..forms import MedicineForm
from ..models import Medicine, ClinicNotification


def _admin_users():
    return User.objects.filter(Q(profile__role="admin") | Q(is_superuser=True)).distinct()


def _notify_admins_low_stock(medicine):
    admins = _admin_users()
    key_prefix = f"medicine-low-stock:{medicine.pk}:"
    for admin in admins:
        ClinicNotification.objects.get_or_create(
            dedupe_key=f"{key_prefix}{admin.pk}",
            defaults={
                "recipient": admin,
                "title": (
                    "Thuốc chưa có tồn kho"
                    if medicine.quantity <= 0
                    else "Thuốc sắp hết"
                ),
                "message": (
                    f"{medicine.name} còn {medicine.quantity} "
                    f"{medicine.unit or 'đơn vị'} trong kho (ngưỡng cảnh báo: 5)."
                ),
            },
        )


def _sync_admin_medicine_alerts():
    admins = list(_admin_users())
    if not admins:
        return

    low_stock_medicines = list(Medicine.objects.filter(quantity__lte=5))
    low_stock_ids = [medicine.pk for medicine in low_stock_medicines]
    stale_alerts = ClinicNotification.objects.filter(
        Q(recipient__profile__role="admin") | Q(recipient__is_superuser=True),
        dedupe_key__startswith="medicine-low-stock:",
    )
    if low_stock_ids:
        stale_alerts = stale_alerts.exclude(
            dedupe_key__in=[
                f"medicine-low-stock:{medicine_id}:{admin.pk}"
                for medicine_id in low_stock_ids
                for admin in admins
            ]
        )
    stale_alerts.update(dedupe_key=None)

    for medicine in low_stock_medicines:
        _notify_admins_low_stock(medicine)

    today = timezone.localdate()
    expiring_medicines = Medicine.objects.filter(
        expiry_date__isnull=False,
        expiry_date__lte=today + timedelta(days=30),
    ).order_by("expiry_date", "name")
    for medicine in expiring_medicines:
        expired = medicine.expiry_date < today
        title = "Thuốc đã hết hạn" if expired else "Thuốc sắp hết hạn"
        expiry_text = "đã hết hạn" if expired else "sẽ hết hạn"
        for admin in admins:
            ClinicNotification.objects.get_or_create(
                dedupe_key=(
                    f"medicine-expiry:{medicine.pk}:"
                    f"{medicine.expiry_date.isoformat()}:{admin.pk}"
                ),
                defaults={
                    "recipient": admin,
                    "title": title,
                    "message": (
                        f"{medicine.name} {expiry_text} ngày "
                        f"{medicine.expiry_date:%d/%m/%Y}."
                    ),
                },
            )


@login_required
@role_required("admin", "doctor")
def medicine_list(request):
    if get_role(request.user) == "admin":
        _sync_admin_medicine_alerts()
    medicines = Medicine.objects.all().order_by("name")
    return render(request, "app/medicines.html", {"medicines": medicines})


@login_required
@role_required("admin")
def medicine_create(request):
    if request.method == "POST":
        form = MedicineForm(request.POST)
        if form.is_valid():
            medicine = form.save()
            if medicine.quantity <= 5:
                _notify_admins_low_stock(medicine)
            messages.success(request, "Đã thêm thuốc vào kho.")
        else:
            messages.error(request, "Vui lòng kiểm tra lại thông tin.")
    return redirect("medicine_list")


@login_required
@role_required("admin")
def medicine_edit(request, pk):
    medicine = get_object_or_404(Medicine, pk=pk)
    if request.method == "POST":
        form = MedicineForm(request.POST, instance=medicine)
        if form.is_valid():
            previous_quantity = medicine.quantity
            medicine = form.save()
            if previous_quantity > 5 and medicine.quantity <= 5:
                _notify_admins_low_stock(medicine)
            messages.success(request, "Đã cập nhật thông tin thuốc.")
    return redirect("medicine_list")


@login_required
@role_required("admin")
def medicine_delete(request, pk):
    get_object_or_404(Medicine, pk=pk).delete()
    messages.success(request, "Đã xóa thuốc khỏi kho.")
    return redirect("medicine_list")
