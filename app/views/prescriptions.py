import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404

from ..decorators import role_required
from ..utils import get_role
from ..models import Appointment, Prescription, Medicine

from .medicine_stock import _notify_admins_low_stock
from .notifications import _notify_appointment_patient, _record_appointment_activity


@login_required
@role_required("admin", "reception", "doctor")
def prescription_list(request):
    role = get_role(request.user)

    rx = (
        Prescription.objects
        .select_related(
            "appointment",
            "appointment__patient",
            "appointment__doctor"
        )
        .order_by("-id")
    )

    if role == "doctor":
        doctor = getattr(request.user, "doctor_profile", None)
        rx = (
            rx.filter(appointment__doctor=doctor)
            if doctor else rx.none()
        )

    appts = (
        Appointment.objects
        .select_related("patient")
        .order_by("-appt_date", "-appt_time")
    )

    if role == "doctor":
        doctor = getattr(request.user, "doctor_profile", None)
        appts = appts.filter(
            doctor=doctor,
            status__in=("Đã xác nhận", "Đang khám", "Hoàn thành", "Đã khám"),
        ) if doctor else appts.none()

    parsed = []

    for r in rx:
        try:
            meds = json.loads(r.medicines or "[]")
        except (json.JSONDecodeError, TypeError):
            meds = []
        if not isinstance(meds, list):
            meds = []

        parsed.append({
            "obj": r,
            "med_count": len(meds),
        })

    # Chuyển QuerySet thành list để json_script trong HTML có thể xử lý
    medicines = list(
        Medicine.objects
        .all()
        .order_by("name")
        .values(
            "id",
            "name",
            "quantity",
            "unit",
            "price",
        )
    )

    return render(
        request,
        "app/prescriptions.html",
        {
            "rx_list": parsed,
            "appointments": appts,
            "role": role,
            "medicines": medicines,
        }
    )


@login_required
@role_required("admin", "doctor")
def prescription_create(request):
    if request.method == "POST":
        appointment_id = request.POST.get("appointment")
        diagnosis = request.POST.get("diagnosis", "")
        note = request.POST.get("note", "")
        medicine_ids = request.POST.getlist("med_id")
        quantities = request.POST.getlist("med_qty")
        directions = request.POST.getlist("med_directions")

        appt = get_object_or_404(Appointment, pk=appointment_id)
        if get_role(request.user) == "doctor":
            doctor = getattr(request.user, "doctor_profile", None)
            if doctor is None or appt.doctor_id != doctor.id:
                messages.error(request, "Bạn chỉ được kê đơn cho lịch khám được phân công.")
                return redirect("prescription_list")
            if appt.status not in ("Đã xác nhận", "Đang khám", "Hoàn thành", "Đã khám"):
                messages.error(request, "Lễ tân cần xác nhận lịch trước khi bác sĩ kê đơn.")
                return redirect("prescription_list")
        requested_quantities = {}
        directions_by_medicine = {}
        invalid_quantity = False
        for index, medicine_id in enumerate(medicine_ids):
            if not medicine_id:
                continue
            try:
                quantity = int(quantities[index])
            except (IndexError, TypeError, ValueError):
                invalid_quantity = True
                break
            if quantity <= 0:
                invalid_quantity = True
                break
            try:
                medicine_id = int(medicine_id)
            except (TypeError, ValueError):
                invalid_quantity = True
                break
            requested_quantities[medicine_id] = requested_quantities.get(medicine_id, 0) + quantity
            if index < len(directions):
                direction = directions[index].strip()
                if direction:
                    directions_by_medicine.setdefault(medicine_id, []).append(direction)
        if invalid_quantity:
            messages.error(request, "Số lượng thuốc phải là số nguyên lớn hơn 0.")
            return redirect("prescription_list")

        with transaction.atomic():
            selected_medicines = list(
                Medicine.objects.select_for_update().filter(pk__in=requested_quantities)
            )
            if len(selected_medicines) != len(requested_quantities):
                messages.error(request, "Có thuốc không còn tồn tại trong kho. Đơn thuốc chưa được lưu.")
                return redirect("prescription_list")

            insufficient_medicine = next(
                (
                    medicine
                    for medicine in selected_medicines
                    if medicine.quantity < requested_quantities[medicine.pk]
                ),
                None,
            )
            if insufficient_medicine is not None:
                messages.error(
                    request,
                    f"Thuốc {insufficient_medicine.name} không đủ số lượng trong kho. Đơn thuốc chưa được lưu.",
                )
                return redirect("prescription_list")

            medicines = []
            for medicine in selected_medicines:
                quantity = requested_quantities[medicine.pk]
                previous_quantity = medicine.quantity
                medicines.append({
                    "medicine_id": medicine.pk,
                    "name": medicine.name,
                    "unit": medicine.unit,
                    "dose": f"{quantity} {medicine.unit or 'đơn vị'}",
                    "directions": "\n".join(dict.fromkeys(directions_by_medicine.get(medicine.pk, []))),
                    "quantity": quantity,
                    "unit_price": medicine.price,
                    "total_price": medicine.price * quantity,
                })
                medicine.quantity -= quantity
                medicine.save(update_fields=["quantity"])
                if previous_quantity > 5 and medicine.quantity <= 5:
                    _notify_admins_low_stock(medicine)

            Prescription.objects.create(
                appointment=appt,
                diagnosis=diagnosis,
                medicines=json.dumps(medicines, ensure_ascii=False),
                note=note,
            )
            if diagnosis.strip():
                appt.diagnosis = diagnosis.strip()
            appt.status = "Hoàn thành"
            appt.save(update_fields=["diagnosis", "status"])
            _record_appointment_activity(
                request.user,
                appt,
                "Kê đơn thuốc và hoàn tất lượt khám",
                "Đã lưu chẩn đoán/đơn thuốc và cập nhật trạng thái lượt khám.",
            )
            _notify_appointment_patient(
                appt,
                "Đơn thuốc và kết quả khám đã sẵn sàng",
                f"Bác sĩ đã cập nhật đơn thuốc và hoàn tất lượt khám ngày {appt.appt_date:%d/%m/%Y}.",
            )
        messages.success(request, "Đã tạo đơn thuốc, lưu giá thuốc và cập nhật kho thuốc.")
    return redirect("prescription_list")


@login_required
@role_required("admin")
def prescription_delete(request, pk):
    get_object_or_404(Prescription, pk=pk).delete()
    messages.success(request, "Đã xóa đơn thuốc.")
    return redirect("prescription_list")
