from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.shortcuts import render, redirect, get_object_or_404

from ..decorators import role_required, ROLE_HOME
from ..utils import get_role
from ..forms import PatientRegisterForm, StaffAccountForm
from ..models import Profile, Patient

from .notifications import _notify_admins


def login_view(request):
    if request.user.is_authenticated:
        return redirect(ROLE_HOME.get(get_role(request.user), "login"))

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is None:
            messages.error(request, "Sai tên đăng nhập hoặc mật khẩu.")
        else:
            login(request, user)
            return redirect(ROLE_HOME.get(get_role(user), "dashboard"))
    return render(request, "app/login.html")


def register_view(request):
    if request.method == "POST":
        form = PatientRegisterForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            user = User.objects.create_user(username=d["username"], password=d["password"], first_name=d["full_name"])
            Profile.objects.create(user=user, role="patient", phone=d.get("phone", ""))
            Patient.objects.create(
                user=user, full_name=d["full_name"], dob=d.get("dob"), gender=d.get("gender", ""),
                phone=d.get("phone", ""), address=d.get("address", ""), email=d.get("email", "")
            )
            login(request, user)
            return redirect("patient_home")
    else:
        form = PatientRegisterForm()
    return render(request, "app/register.html", {"form": form})


def logout_view(request):
    logout(request)
    return redirect("home")


@login_required
@role_required("admin")
def staff_list(request):
    staff_profiles = Profile.objects.filter(role__in=["admin", "reception"]).select_related("user")
    return render(request, "app/staff.html", {"staff_profiles": staff_profiles, "form": StaffAccountForm()})


@login_required
@role_required("admin")
def staff_create(request):
    if request.method == "POST":
        form = StaffAccountForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            user = User.objects.create_user(username=d["username"], password=d["password"], first_name=d["full_name"])
            if d["role"] == "admin":
                user.is_staff = True
                user.save()
            Profile.objects.create(user=user, role=d["role"], phone=d.get("phone", ""))
            _notify_admins(
                "Tài khoản nhân viên mới",
                f"Admin đã tạo tài khoản {d['full_name']} "
                f"({d['username']}) với vai trò {d['role']}.",
                exclude_user=request.user,
            )
            messages.success(request, "Đã tạo tài khoản.")
        else:
            messages.error(request, "Vui lòng kiểm tra lại thông tin.")
    return redirect("staff_list")


@login_required
@role_required("admin")
def staff_delete(request, pk):
    profile = get_object_or_404(Profile, pk=pk)
    staff_name = profile.user.get_full_name() or profile.user.username
    staff_username = profile.user.username
    staff_role = profile.get_role_display()
    _notify_admins(
        "Tài khoản nhân viên đã bị xóa",
        f"Tài khoản {staff_name} ({staff_username}), vai trò {staff_role}, đã bị xóa.",
        exclude_user=request.user,
    )
    profile.user.delete()
    messages.success(request, "Đã xóa tài khoản.")
    return redirect("staff_list")
