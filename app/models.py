import uuid

from django.contrib.auth.models import User
from django.db import models


class Profile(models.Model):
    ROLE_CHOICES = [
        ("admin", "Quản trị viên"),
        ("reception", "Lễ tân"),
        ("doctor", "Bác sĩ"),
        ("patient", "Bệnh nhân"),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    phone = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.get_role_display()})"


class Department(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Doctor(models.Model):
    user = models.OneToOneField(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="doctor_profile")
    full_name = models.CharField(max_length=100)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="doctors")
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    work_days = models.CharField(max_length=50, blank=True, help_text="vd: T2,T3,T4")
    work_hours = models.CharField(max_length=50, blank=True, help_text="vd: 08:00 - 17:00")
    avatar_color = models.CharField(max_length=10, default="#2451B0")

    def __str__(self):
        return self.full_name


class Patient(models.Model):
    GENDER_CHOICES = [("Nam", "Nam"), ("Nữ", "Nữ"), ("Khác", "Khác")]
    user = models.OneToOneField(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="patient_profile")
    full_name = models.CharField(max_length=100)
    dob = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    allergies = models.TextField(blank=True, help_text="Dị ứng (nếu có)")
    medical_history = models.TextField(blank=True, help_text="Tiền sử bệnh / hồ sơ bệnh án")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.full_name


class Appointment(models.Model):
    STATUS_CHOICES = [
        ("Chờ xác nhận", "Chờ xác nhận"),
        ("Đã xác nhận", "Đã xác nhận"),
        ("Đang khám", "Đang khám"),
        ("Đã khám", "Đã khám"),
        ("Hoàn thành", "Hoàn thành"),
        ("Đã hủy", "Đã hủy"),
        ("Không đến", "Không đến"),
    ]
    SOURCE_CHOICES = [("Lễ tân", "Lễ tân"), ("Chatbot AI", "Chatbot AI"), ("Bệnh nhân", "Bệnh nhân")]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="appointments")
    doctor = models.ForeignKey(Doctor, on_delete=models.SET_NULL, null=True, blank=True, related_name="appointments")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    service = models.ForeignKey("Service", on_delete=models.SET_NULL, null=True, blank=True, related_name="appointments")
    public_reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    appt_date = models.DateField()
    appt_time = models.TimeField()
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="Chờ xác nhận")
    symptom_note = models.TextField(blank=True)
    allergies_at_booking = models.TextField(blank=True)
    medical_history_at_booking = models.TextField(blank=True)
    current_medications = models.TextField(blank=True)
    has_insurance = models.BooleanField(default=False)
    insurance_number = models.CharField(max_length=50, blank=True)
    exam_result = models.TextField(blank=True, help_text="Kết quả khám lâm sàng")
    diagnosis = models.TextField(blank=True)
    treatment = models.TextField(blank=True)
    doctor_note = models.TextField(blank=True, help_text="Lời dặn của bác sĩ")
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="Lễ tân")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-appt_date", "appt_time"]

    @property
    def booking_code(self):
        return f"AT-{self.pk:04d}"

    @property
    def legacy_booking_code(self):
        digits = f"{self.public_reference.int % 10**12:012d}"
        return f"{self.booking_code}-{digits[:4]}-{digits[4:8]}-{digits[8:]}"

    def __str__(self):
        return f"{self.patient.full_name} - {self.appt_date} {self.appt_time}"


class AppointmentActivity(models.Model):
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activities",
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointment_activities",
    )
    action = models.CharField(max_length=100)
    details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class ClinicNotification(models.Model):
    recipient = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="clinic_notifications",
    )
    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    title = models.CharField(max_length=150)
    message = models.TextField()
    dedupe_key = models.CharField(max_length=180, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class DoctorTimeOff(models.Model):
    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="time_off_periods",
    )
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    reason = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_doctor_time_off",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "start_time"]

    def clean(self):
        from django.core.exceptions import ValidationError

        if (self.start_time is None) != (self.end_time is None):
            raise ValidationError("Cần nhập cả giờ bắt đầu và giờ kết thúc, hoặc để trống cả hai để nghỉ cả ngày.")
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError({"end_time": "Giờ kết thúc phải sau giờ bắt đầu."})


class Medicine(models.Model):
    name = models.CharField(max_length=150, verbose_name="Tên thuốc")
    category = models.CharField(max_length=100, blank=True, verbose_name="Loại thuốc")
    quantity = models.IntegerField(default=0, verbose_name="Số lượng tồn kho")
    unit = models.CharField(max_length=30, blank=True, verbose_name="Đơn vị", help_text="vd: viên, chai, gói")
    price = models.IntegerField(default=0, verbose_name="Giá (VNĐ/đơn vị)")
    manufacturer = models.CharField(max_length=150, blank=True, verbose_name="Nhà sản xuất")
    expiry_date = models.DateField(null=True, blank=True, verbose_name="Hạn sử dụng")

    def __str__(self):
        return self.name


class Prescription(models.Model):
    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="prescriptions")
    diagnosis = models.CharField(max_length=255, blank=True)
    medicines = models.TextField(blank=True, help_text="JSON: [{medicine_id, name, dose, quantity}]")
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Service(models.Model):
    name = models.CharField(max_length=150, verbose_name="Tên dịch vụ")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="services")
    price = models.IntegerField(default=0, verbose_name="Giá (VNĐ)")
    description = models.TextField(blank=True)

    def __str__(self):
        return f"{self.name} — {self.price} đ"


class Invoice(models.Model):
    STATUS_CHOICES = [("Chưa thanh toán", "Chưa thanh toán"), ("Đã thanh toán", "Đã thanh toán")]
    PAYMENT_METHOD_CHOICES = [("cash", "Tiền mặt"), ("qr", "Chuyển khoản QR")]
    INSURANCE_STATUS_CHOICES = [
        ("not_applicable", "Không áp dụng"),
        ("pending", "Chờ xác minh"),
        ("verified", "Đã xác minh hợp lệ"),
        ("invalid", "Không hợp lệ"),
    ]
    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="invoices")
    service = models.ForeignKey(Service, on_delete=models.SET_NULL, null=True, blank=True)
    service_amount = models.IntegerField(default=0, verbose_name="Chi phí khám/dịch vụ")
    medicine_amount = models.IntegerField(default=0, verbose_name="Tiền thuốc")
    insurance_status = models.CharField(
        max_length=20,
        choices=INSURANCE_STATUS_CHOICES,
        default="not_applicable",
    )
    insurance_covered_amount = models.IntegerField(default=0, verbose_name="BHYT chi trả")
    insurance_verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_insurance_invoices",
    )
    insurance_verified_at = models.DateTimeField(null=True, blank=True)
    amount = models.IntegerField(default=0)
    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHOD_CHOICES, default="cash")
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="Chưa thanh toán")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    sepay_transaction_id = models.PositiveBigIntegerField(null=True, blank=True, unique=True, editable=False)

    @property
    def payment_code(self):
        return f"DH{self.pk:08d}"
