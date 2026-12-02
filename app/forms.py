from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from .models import Department, Doctor, Patient, Appointment, Prescription, Invoice, Medicine, Service, DoctorTimeOff
from .scheduling import appointments_affected_by_time_off, available_slots


class VietnameseDateInput(forms.DateInput):
    input_type = "text"
    format = "%d/%m/%Y"

    def __init__(self, attrs=None, **kwargs):
        attrs = {
            **(attrs or {}),
            "class": "js-date-picker",
            "placeholder": "dd/mm/yyyy",
            "inputmode": "numeric",
            "pattern": r"\d{2}/\d{2}/\d{4}",
            "maxlength": "10",
        }
        super().__init__(attrs=attrs, **kwargs)


class PatientRegisterForm(forms.Form):
    full_name = forms.CharField(label="Họ và tên", max_length=100)
    username = forms.CharField(label="Tên đăng nhập", max_length=150)
    password = forms.CharField(label="Mật khẩu", widget=forms.PasswordInput, min_length=6)
    phone = forms.CharField(label="Số điện thoại", max_length=20, required=False)
    dob = forms.DateField(
        label="Ngày sinh",
        required=False,
        widget=VietnameseDateInput(),
    )
    gender = forms.ChoiceField(label="Giới tính", choices=Patient.GENDER_CHOICES, required=False)
    email = forms.EmailField(label="Email", required=False)
    address = forms.CharField(label="Địa chỉ", max_length=255, required=False)

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Tên đăng nhập đã tồn tại.")
        return username


class StaffAccountForm(forms.Form):
    ROLE_CHOICES = [("reception", "Lễ tân"), ("admin", "Quản trị viên")]
    full_name = forms.CharField(label="Họ và tên", max_length=100)
    username = forms.CharField(label="Tên đăng nhập", max_length=150)
    password = forms.CharField(label="Mật khẩu", widget=forms.PasswordInput, min_length=6)
    role = forms.ChoiceField(label="Vai trò", choices=ROLE_CHOICES)
    phone = forms.CharField(label="Số điện thoại", max_length=20, required=False)
    email = forms.EmailField(label="Email", required=False)

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Tên đăng nhập đã tồn tại.")
        return username


class DoctorAccountForm(forms.Form):
    full_name = forms.CharField(label="Họ và tên", max_length=100)
    department = forms.ModelChoiceField(label="Khoa khám", queryset=Department.objects.all())
    phone = forms.CharField(label="Số điện thoại", max_length=20, required=False)
    email = forms.EmailField(label="Email", required=False)
    work_days = forms.CharField(label="Ngày làm việc", max_length=50, required=False, help_text="vd: T2,T3,T4")
    work_hours = forms.CharField(label="Giờ làm việc", max_length=50, required=False, help_text="vd: 08:00 - 17:00")
    username = forms.CharField(label="Tên đăng nhập", max_length=150, required=False)
    password = forms.CharField(label="Mật khẩu", widget=forms.PasswordInput, required=False)

    def clean_username(self):
        username = self.cleaned_data.get("username")
        if username and User.objects.filter(username=username).exists():
            raise forms.ValidationError("Tên đăng nhập đã tồn tại.")
        return username


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ["name", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class DoctorEditForm(forms.ModelForm):
    class Meta:
        model = Doctor
        fields = ["full_name", "department", "phone", "email", "work_days", "work_hours"]


class DoctorTimeOffForm(forms.ModelForm):
    class Meta:
        model = DoctorTimeOff
        fields = ["doctor", "date", "start_time", "end_time", "reason"]
        widgets = {
            "date": VietnameseDateInput(),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, resolve_conflicts=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.resolve_conflicts = resolve_conflicts

    def clean_date(self):
        off_date = self.cleaned_data["date"]
        if off_date < timezone.localdate():
            raise forms.ValidationError("Ngày nghỉ không thể nằm trong quá khứ.")
        return off_date

    def _post_clean(self):
        super()._post_clean()
        if not self.resolve_conflicts and not self.errors and appointments_affected_by_time_off(self.instance):
            self.add_error(
                "date",
                "Không thể chặn khung giờ vì đã có lịch hẹn đang hoạt động trong khoảng này.",
            )


class PatientForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = ["full_name", "dob", "gender", "phone", "address", "email", "allergies", "medical_history"]
        widgets = {
            "dob": VietnameseDateInput(),
            "medical_history": forms.Textarea(attrs={"rows": 3}),
        }


class PatientSelfForm(forms.ModelForm):
    """Bệnh nhân dùng form này để tự cập nhật hồ sơ của mình."""
    class Meta:
        model = Patient
        fields = ["full_name", "dob", "gender", "phone", "address", "email", "allergies", "medical_history"]
        widgets = {
            "dob": VietnameseDateInput(),
            "allergies": forms.TextInput(),
            "medical_history": forms.Textarea(attrs={"rows": 3}),
        }


class PublicBookingForm(forms.Form):
    full_name = forms.CharField(label="Họ và tên", max_length=100)
    phone = forms.CharField(label="Số điện thoại", max_length=20)
    email = forms.EmailField(label="Email", required=False)
    dob = forms.DateField(
        label="Ngày sinh",
        required=False,
        widget=VietnameseDateInput(),
    )
    gender = forms.ChoiceField(
        label="Giới tính",
        choices=[("", "Chọn giới tính"), *Patient.GENDER_CHOICES],
        required=False,
    )
    department = forms.ModelChoiceField(label="Chuyên khoa", queryset=Department.objects.all())
    service = forms.ModelChoiceField(
        label="Loại dịch vụ",
        queryset=Service.objects.filter(department__isnull=False).select_related("department").order_by("name"),
    )
    doctor = forms.ModelChoiceField(label="Bác sĩ", queryset=Doctor.objects.select_related("department").all())
    appt_date = forms.DateField(
        label="Ngày khám",
        widget=VietnameseDateInput(),
    )
    appt_time = forms.TimeField(
        label="Giờ khám",
        widget=forms.TimeInput(attrs={"type": "time"}),
    )
    symptom_note = forms.CharField(
        label="Triệu chứng hiện tại",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    allergies_at_booking = forms.CharField(
        label="Dị ứng",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    medical_history_at_booking = forms.CharField(
        label="Tiền sử bệnh",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    current_medications = forms.CharField(
        label="Thuốc đang sử dụng",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    insurance_type = forms.ChoiceField(
        label="Hình thức khám",
        choices=[
            ("", "— Chọn hình thức khám —"),
            ("self_pay", "Không sử dụng BHYT"),
            ("insurance", "Có sử dụng BHYT"),
        ],
    )
    insurance_number = forms.CharField(
        label="Mã số thẻ BHYT",
        max_length=50,
        required=False,
    )

    def clean(self):
        cleaned_data = super().clean()
        department = cleaned_data.get("department")
        service = cleaned_data.get("service")
        doctor = cleaned_data.get("doctor")
        appt_date = cleaned_data.get("appt_date")
        appt_time = cleaned_data.get("appt_time")

        if department and doctor and doctor.department_id != department.id:
            self.add_error("doctor", "Bác sĩ không thuộc chuyên khoa đã chọn.")

        if service and department and service.department_id != department.id:
            self.add_error("service", "Dịch vụ không thuộc chuyên khoa đã chọn.")

        if appt_date and appt_date < timezone.localdate():
            self.add_error("appt_date", "Ngày khám không thể ở trong quá khứ.")

        if doctor and appt_date and appt_time:
            if appt_time not in available_slots(doctor, appt_date):
                self.add_error("appt_time", "Khung giờ này không nằm trong lịch rảnh của bác sĩ.")

        if (
            cleaned_data.get("insurance_type") == "insurance"
            and not cleaned_data.get("insurance_number", "").strip()
        ):
            self.add_error("insurance_number", "Vui lòng nhập mã số thẻ BHYT.")
        elif cleaned_data.get("insurance_type") != "insurance":
            cleaned_data["insurance_number"] = ""

        return cleaned_data


class AppointmentForm(forms.ModelForm):
    class Meta:
        model = Appointment
        fields = ["patient", "doctor", "department", "appt_date", "appt_time", "symptom_note", "status"]
        widgets = {
            "appt_date": VietnameseDateInput(),
            "appt_time": forms.TimeInput(attrs={"type": "time"}),
            "symptom_note": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, allow_completion=False, **kwargs):
        super().__init__(*args, **kwargs)
        if allow_completion:
            self.fields["status"].choices = Appointment.STATUS_CHOICES
        else:
            choices = [
                ("Chờ xác nhận", "Chờ xác nhận"),
                ("Đã xác nhận", "Đã xác nhận"),
                ("Đã hủy", "Đã hủy"),
            ]
            if self.instance.pk and self.instance.status not in {choice[0] for choice in choices}:
                choices.append((self.instance.status, self.instance.status))
            self.fields["status"].choices = choices

    def clean(self):
        cleaned_data = super().clean()
        doctor = cleaned_data.get("doctor")
        department = cleaned_data.get("department")
        appt_date = cleaned_data.get("appt_date")
        appt_time = cleaned_data.get("appt_time")

        if doctor and department and doctor.department_id != department.id:
            self.add_error("doctor", "Bác sĩ không thuộc khoa khám đã chọn.")

        if doctor and appt_date and appt_time:
            if appt_time not in available_slots(
                doctor,
                appt_date,
                exclude_appointment_id=self.instance.pk,
            ):
                self.add_error("appt_time", "Bác sĩ không rảnh vào khung giờ này.")

        return cleaned_data


class ExamForm(forms.ModelForm):
    """Bác sĩ dùng form này để nhập kết quả khám bệnh."""
    class Meta:
        model = Appointment
        fields = ["exam_result", "diagnosis", "treatment", "doctor_note", "status"]
        widgets = {
            "exam_result": forms.Textarea(attrs={"rows": 2}),
            "diagnosis": forms.Textarea(attrs={"rows": 2}),
            "treatment": forms.Textarea(attrs={"rows": 2}),
            "doctor_note": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [
            ("Hoàn thành", "Hoàn thành"),
            ("Đã hủy", "Đã hủy"),
        ]


class PrescriptionForm(forms.Form):
    appointment = forms.ModelChoiceField(label="Chọn lượt khám", queryset=Appointment.objects.all())
    diagnosis = forms.CharField(label="Chẩn đoán", max_length=255, required=False)
    note = forms.CharField(label="Ghi chú", widget=forms.Textarea(attrs={"rows": 2}), required=False)


class MedicineForm(forms.ModelForm):
    class Meta:
        model = Medicine
        fields = ["name", "category", "quantity", "unit", "price", "manufacturer", "expiry_date"]
        widgets = {"expiry_date": VietnameseDateInput()}


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ["name", "department", "price", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class InvoiceForm(forms.ModelForm):
    insurance_card_number = forms.CharField(label="Mã thẻ BHYT bổ sung", max_length=50, required=False)
    amount = forms.IntegerField(
        label="Chi phí khám/dịch vụ (VNĐ)",
        min_value=0,
        required=True,
    )
    insurance_status = forms.ChoiceField(
        label="Kết quả xác minh BHYT",
        choices=Invoice.INSURANCE_STATUS_CHOICES,
        required=False,
        initial="not_applicable",
    )
    insurance_covered_amount = forms.IntegerField(
        label="Số tiền BHYT chi trả (VNĐ)",
        min_value=0,
        required=False,
        initial=0,
    )

    class Meta:
        model = Invoice
        fields = [
            "appointment",
            "service",
            "amount",
            "status",
            "insurance_status",
            "insurance_covered_amount",
        ]

    def clean(self):
        cleaned_data = super().clean()
        appointment = cleaned_data.get("appointment")
        insurance_status = cleaned_data.get("insurance_status")
        covered_amount = cleaned_data.get("insurance_covered_amount") or 0

        if appointment is None:
            return cleaned_data

        card_number = cleaned_data.get("insurance_card_number")
        if card_number and (not insurance_status or insurance_status == "not_applicable"):
            self.add_error("insurance_status", "Vui lòng chọn kết quả xác minh cho mã thẻ BHYT đã nhập.")
        if not appointment.has_insurance and not card_number:
            if not insurance_status:
                insurance_status = "not_applicable"
                cleaned_data["insurance_status"] = "not_applicable"
            if insurance_status != "not_applicable":
                self.add_error("insurance_status", "Lượt khám này không khai báo sử dụng BHYT.")
            if covered_amount:
                self.add_error("insurance_covered_amount", "Không thể nhập tiền BHYT cho lượt khám không sử dụng BHYT.")
        elif not insurance_status or insurance_status == "not_applicable":
            self.add_error("insurance_status", "Vui lòng ghi nhận kết quả xác minh thẻ BHYT.")
        elif insurance_status != "verified" and covered_amount:
            self.add_error(
                "insurance_covered_amount",
                "Chỉ nhập số tiền BHYT chi trả sau khi xác minh thẻ hợp lệ.",
            )

        return cleaned_data
