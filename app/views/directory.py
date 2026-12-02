from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404

from ..decorators import role_required
from ..forms import DoctorAccountForm, DepartmentForm, DoctorEditForm, PatientForm, ServiceForm
from ..models import Profile, Department, Doctor, Patient, Service
from ..utils import get_role

from .notifications import _notify_admins


@login_required
@role_required("admin")
def department_list(request):
    departments = Department.objects.all().order_by("name")
    return render(request, "app/departments.html", {"departments": departments})


@login_required
@role_required("admin")
def department_save(request, pk=None):
    instance = get_object_or_404(Department, pk=pk) if pk else None
    if request.method == "POST":
        form = DepartmentForm(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, "Đã lưu khoa khám.")
    return redirect("department_list")


@login_required
@role_required("admin")
def department_delete(request, pk):
    get_object_or_404(Department, pk=pk).delete()
    messages.success(request, "Đã xóa khoa khám.")
    return redirect("department_list")


@login_required
@role_required("admin", "reception", "doctor")
def doctor_list(request):
    doctors = Doctor.objects.select_related("department").order_by("full_name")
    form = DoctorAccountForm()
    departments = Department.objects.all().order_by("name")
    return render(request, "app/doctors.html", {"doctors": doctors, "form": form, "departments": departments})


@login_required
@role_required("admin")
def doctor_create(request):
    if request.method == "POST":
        form = DoctorAccountForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            user = None
            if d.get("username") and d.get("password"):
                user = User.objects.create_user(username=d["username"], password=d["password"], first_name=d["full_name"])
                Profile.objects.create(user=user, role="doctor", phone=d.get("phone", ""))
            Doctor.objects.create(
                user=user, full_name=d["full_name"], department=d["department"], phone=d.get("phone", ""),
                email=d.get("email", ""), work_days=d.get("work_days", ""), work_hours=d.get("work_hours", "")
            )
            _notify_admins(
                "Bác sĩ mới được thêm",
                f"Đã thêm hồ sơ bác sĩ {d['full_name']}"
                + (f" (tài khoản {user.username})." if user else "."),
                exclude_user=request.user,
            )
            messages.success(request, "Đã thêm bác sĩ.")
        else:
            messages.error(request, "Vui lòng kiểm tra lại thông tin.")
    return redirect("doctor_list")


@login_required
@role_required("admin")
def doctor_edit(request, pk):
    doctor = get_object_or_404(Doctor, pk=pk)
    if request.method == "POST":
        previous_work_days = doctor.work_days
        previous_work_hours = doctor.work_hours
        form = DoctorEditForm(request.POST, instance=doctor)
        if form.is_valid():
            doctor = form.save()
            if (
                doctor.work_days != previous_work_days
                or doctor.work_hours != previous_work_hours
            ):
                _notify_admins(
                    "Lịch làm việc bác sĩ đã thay đổi",
                    f"{doctor.full_name}: {doctor.work_days or 'chưa cập nhật ngày làm việc'}; "
                    f"{doctor.work_hours or 'chưa cập nhật giờ khám'}.",
                    exclude_user=request.user,
                )
            messages.success(request, "Đã cập nhật thông tin bác sĩ.")
    return redirect("doctor_list")


@login_required
@role_required("admin")
def doctor_delete(request, pk):
    doctor = get_object_or_404(Doctor, pk=pk)
    _notify_admins(
        "Hồ sơ bác sĩ đã bị xóa",
        f"Hồ sơ bác sĩ {doctor.full_name} đã bị xóa.",
        exclude_user=request.user,
    )
    doctor.delete()
    messages.success(request, "Đã xóa bác sĩ.")
    return redirect("doctor_list")


def _patients_for_user(user):
    patients = Patient.objects.all()
    if get_role(user) == "doctor":
        patients = patients.filter(appointments__doctor__user=user).distinct()
    return patients


@login_required
@role_required("admin", "reception", "doctor")
def patient_list(request):
    q = request.GET.get("q", "").strip()
    patients = _patients_for_user(request.user).order_by("-id")
    if q:
        patients = patients.filter(Q(full_name__icontains=q) | Q(phone__icontains=q))
    return render(request, "app/patients.html", {"patients": patients, "q": q})


@login_required
@role_required("admin", "reception")
def patient_create(request):
    if request.method == "POST":
        form = PatientForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Đã thêm bệnh nhân.")
    return redirect("patient_list")


@login_required
@role_required("admin", "reception", "doctor")
def patient_edit(request, pk):
    patient = get_object_or_404(_patients_for_user(request.user), pk=pk)
    if request.method == "POST":
        form = PatientForm(request.POST, instance=patient)
        if form.is_valid():
            form.save()
            messages.success(request, "Đã cập nhật hồ sơ bệnh nhân.")
    return redirect("patient_list")


@login_required
@role_required("admin")
def patient_delete(request, pk):
    get_object_or_404(Patient, pk=pk).delete()
    messages.success(request, "Đã xóa hồ sơ bệnh nhân.")
    return redirect("patient_list")


@login_required
@role_required("admin", "reception")
def service_list(request):
    services = Service.objects.select_related("department").order_by("name")
    departments_all = Department.objects.all().order_by("name")
    return render(request, "app/services.html", {"services": services, "departments_all": departments_all})


@login_required
@role_required("admin")
def service_create(request):
    if request.method == "POST":
        form = ServiceForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Đã thêm dịch vụ.")
    return redirect("service_list")


@login_required
@role_required("admin")
def service_edit(request, pk):
    service = get_object_or_404(Service, pk=pk)
    if request.method == "POST":
        form = ServiceForm(request.POST, instance=service)
        if form.is_valid():
            form.save()
            messages.success(request, "Đã cập nhật dịch vụ.")
    return redirect("service_list")


@login_required
@role_required("admin")
def service_delete(request, pk):
    get_object_or_404(Service, pk=pk).delete()
    messages.success(request, "Đã xóa dịch vụ.")
    return redirect("service_list")
