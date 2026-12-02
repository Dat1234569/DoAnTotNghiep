from datetime import date, datetime, timedelta
import json
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .forms import PatientRegisterForm, PatientSelfForm
from .forms import ExamForm, PublicBookingForm, VietnameseDateInput, DoctorTimeOffForm
from .models import (
    Appointment, AppointmentActivity, ClinicNotification, Department, Doctor,
    DoctorTimeOff, Invoice, Medicine, Patient, Prescription, Profile, Service,
)
from .scheduling import available_slots, scheduled_slots
from .views.invoices import _medicine_amounts_by_appointment
from .views.medicine_stock import _sync_admin_medicine_alerts
from .views.reports import _new_patients_this_month


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class PatientAccessTests(TestCase):
    def test_doctor_access_is_limited_to_assigned_patients(self):
        user = User.objects.create_user(username="assigned-doctor")
        Profile.objects.create(user=user, role="doctor")
        doctor = Doctor.objects.create(user=user, full_name="Test Doctor")
        assigned = Patient.objects.create(full_name="Patient Assigned")
        unrelated = Patient.objects.create(full_name="Patient Unrelated")
        for day in (1, 2):
            Appointment.objects.create(
                patient=assigned, doctor=doctor, appt_date=date(2026, 12, day), appt_time="09:00",
            )
        self.client.force_login(user)
        url = reverse("patient_list")
        self.assertEqual(list(self.client.get(url).context["patients"]), [assigned])
        self.assertFalse(self.client.get(url, {"q": "Unrelated"}).context["patients"].exists())
        self.assertEqual(self.client.post(reverse("patient_edit", args=[unrelated.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("patient_edit", args=[assigned.pk]), {
            "full_name": "Patient Updated",
        }).status_code, 302)
        assigned.refresh_from_db()
        self.assertEqual(assigned.full_name, "Patient Updated")

        reception = User.objects.create_user(username="patient-directory-reception")
        Profile.objects.create(user=reception, role="reception")
        self.client.force_login(reception)
        self.assertEqual(list(self.client.get(url, {"q": "Unrelated"}).context["patients"]), [unrelated])


class DateInputFormatTests(SimpleTestCase):
    def test_public_booking_symptoms_are_optional(self):
        self.assertFalse(PublicBookingForm.base_fields["symptom_note"].required)

    def test_public_booking_date_fields_use_day_month_year_inputs(self):
        for field_name in ("dob", "appt_date"):
            field = PublicBookingForm.base_fields[field_name]
            self.assertIsInstance(field.widget, VietnameseDateInput)
            self.assertEqual(field.widget.attrs["placeholder"], "dd/mm/yyyy")
            self.assertEqual(field.widget.attrs["pattern"], r"\d{2}/\d{2}/\d{4}")
            self.assertIn("js-date-picker", field.widget.attrs["class"])
            self.assertEqual(field.clean("07/03/2001"), date(2001, 3, 7))

    def test_registration_date_input_uses_day_month_year(self):
        date_field = PatientRegisterForm.base_fields["dob"]
        rendered = str(PatientRegisterForm()["dob"])

        self.assertIn('type="text"', rendered)
        self.assertIn('placeholder="dd/mm/yyyy"', rendered)
        self.assertEqual(date_field.clean("07/03/2001"), date(2001, 3, 7))

    def test_profile_form_parses_day_month_year_date(self):
        form = PatientSelfForm(data={"full_name": "Nguyen Van A", "dob": "07/03/2001"})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["dob"], date(2001, 3, 7))

    def test_profile_form_displays_date_in_day_month_year(self):
        form = PatientSelfForm(instance=Patient(full_name="Nguyen Van A", dob=date(2001, 3, 7)))

        self.assertIn('value="07/03/2001"', str(form["dob"]))

    def test_profile_form_still_accepts_iso_date(self):
        form = PatientSelfForm(data={"full_name": "Nguyen Van A", "dob": "2001-03-07"})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["dob"], date(2001, 3, 7))


class ENTSeedCatalogTests(TestCase):
    def test_seeded_ent_services_have_unpriced_placeholder_values(self):
        service = Service.objects.get(name="Đo thính lực đơn âm")

        self.assertEqual(service.department.name, "Tai")
        self.assertEqual(service.price, 0)
        self.assertTrue(service.description)

    def test_seeded_medicines_are_unstocked_and_not_prescribable(self):
        medicine = Medicine.objects.get(name="Loratadine 10mg")

        self.assertEqual(medicine.quantity, 0)
        self.assertEqual(medicine.price, 0)
        self.assertIsNone(medicine.expiry_date)


class PublicNavigationTests(SimpleTestCase):
    def test_patient_navigation_shows_patient_area_link(self):
        user = User(username="patient")

        rendered = render_to_string(
            "app/public_nav.html",
            {"user": user, "current_role": "patient"},
        )

        self.assertIn('href="/patient/" class="btn btn-outline">Khu vực bệnh nhân</a>', rendered)
        self.assertIn('href="/logout/" class="btn btn-outline">Đăng xuất</a>', rendered)

    def test_signed_out_navigation_remains_unchanged(self):
        rendered = render_to_string(
            "app/public_nav.html",
            {"user": AnonymousUser(), "current_role": None},
        )

        self.assertIn('href="/login/" class="btn btn-outline">Đăng nhập</a>', rendered)
        self.assertNotIn("Khu vực bệnh nhân", rendered)


class DoctorScheduleTests(SimpleTestCase):
    def test_schedule_creates_half_hour_slots_on_configured_weekdays(self):
        doctor = SimpleNamespace(work_days="T2-T3", work_hours="08:00 - 09:00")
        next_monday = date.today() + timedelta(days=(7 - date.today().weekday()))

        self.assertEqual(
            [slot.strftime("%H:%M") for slot in scheduled_slots(doctor, next_monday)],
            ["08:00", "08:30"],
        )

    def test_schedule_has_no_slots_outside_working_days(self):
        doctor = SimpleNamespace(work_days="T2", work_hours="08:00 - 09:00")
        next_tuesday = date.today() + timedelta(days=(8 - date.today().weekday()) % 7)
        if next_tuesday <= date.today():
            next_tuesday += timedelta(days=7)

        self.assertEqual(scheduled_slots(doctor, next_tuesday), [])

    def test_invalid_time_range_does_not_create_slots(self):
        doctor = SimpleNamespace(work_days="T2", work_hours="25:00 - 26:00")
        next_monday = date.today() + timedelta(days=(7 - date.today().weekday()))

        self.assertEqual(scheduled_slots(doctor, next_monday), [])


class DoctorTimeOffTests(TestCase):
    def setUp(self):
        appointment_date = date.today() + timedelta(days=7)
        work_day = "CN" if appointment_date.weekday() == 6 else f"T{appointment_date.weekday() + 2}"
        self.doctor = Doctor.objects.create(
            full_name="Time Off Doctor",
            work_days=work_day,
            work_hours="08:00 - 10:00",
        )
        self.appointment_date = appointment_date

    def test_full_day_and_partial_time_off_remove_available_slots(self):
        DoctorTimeOff.objects.create(
            doctor=self.doctor,
            date=self.appointment_date,
            start_time="08:30",
            end_time="09:30",
            reason="Meeting",
        )
        self.assertEqual(
            [slot.strftime("%H:%M") for slot in available_slots(self.doctor, self.appointment_date)],
            ["08:00", "09:30"],
        )

        DoctorTimeOff.objects.create(doctor=self.doctor, date=self.appointment_date, reason="Leave")
        self.assertEqual(available_slots(self.doctor, self.appointment_date), [])

    def test_time_off_form_rejects_existing_appointment_conflicts(self):
        Appointment.objects.create(
            patient=Patient.objects.create(full_name="Booked patient"),
            doctor=self.doctor,
            appt_date=self.appointment_date,
            appt_time="08:00",
        )
        form = DoctorTimeOffForm(data={
            "doctor": self.doctor.pk,
            "date": self.appointment_date.strftime("%d/%m/%Y"),
            "start_time": "08:15",
            "end_time": "08:45",
            "reason": "Leave",
        })

        self.assertFalse(form.is_valid())
        self.assertIn("date", form.errors)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_staff_can_add_time_off_and_public_slots_are_removed(self):
        reception_user = User.objects.create_user(username="schedule-reception", password="pass123")
        Profile.objects.create(user=reception_user, role="reception")
        self.client.force_login(reception_user)
        page = self.client.get(reverse("doctor_schedule"))
        self.assertContains(page, "Thêm thời gian nghỉ")

        response = self.client.post(reverse("doctor_schedule"), {
            "doctor": self.doctor.pk,
            "date": self.appointment_date.strftime("%d/%m/%Y"),
            "start_time": "",
            "end_time": "",
            "reason": "Bác sĩ nghỉ",
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(DoctorTimeOff.objects.filter(doctor=self.doctor).count(), 1)
        self.assertEqual(available_slots(self.doctor, self.appointment_date), [])
        self.assertTrue(AppointmentActivity.objects.filter(action="Chặn lịch bác sĩ").exists())


    def test_staff_time_off_change_notifies_admin(self):
        reception_user = User.objects.create_user(
            username="timeoff-reception-admin-alert",
            password="test-password",
        )
        admin_user = User.objects.create_user(
            username="timeoff-admin-alert",
            password="test-password",
        )
        Profile.objects.create(user=reception_user, role="reception")
        Profile.objects.create(user=admin_user, role="admin")
        self.client.force_login(reception_user)

        self.client.post(reverse("doctor_schedule"), {
            "doctor": self.doctor.pk,
            "date": self.appointment_date.strftime("%d/%m/%Y"),
            "start_time": "",
            "end_time": "",
            "reason": "Bác sĩ nghỉ",
        })

        notification = ClinicNotification.objects.get(
            recipient=admin_user,
            title="Bác sĩ có lịch nghỉ mới",
        )
        self.assertIn(self.doctor.full_name, notification.message)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_time_off_preview_reschedules_affected_visits_and_rejects_conflicting_choices(self):
        staff = User.objects.create_user(username="time-off-staff")
        Profile.objects.create(user=staff, role="reception")
        patient_user = User.objects.create_user(username="time-off-patient")
        first = Appointment.objects.create(
            patient=Patient.objects.create(user=patient_user, full_name="Affected patient"),
            doctor=self.doctor, appt_date=self.appointment_date, appt_time="08:00",
            status="Đã xác nhận",
        )
        second = Appointment.objects.create(
            patient=Patient.objects.create(full_name="Guest patient", phone="0901234567"),
            doctor=self.doctor, appt_date=self.appointment_date, appt_time="08:30",
        )
        leave = {
            "doctor": self.doctor.pk, "date": self.appointment_date.strftime("%d/%m/%Y"),
            "start_time": "08:00", "end_time": "09:00", "reason": "Leave",
        }
        self.client.force_login(staff)
        url = reverse("doctor_schedule")
        preview = self.client.post(url, leave)
        self.assertContains(preview, "Lượt khám bị ảnh hưởng (2)")
        self.assertContains(preview, "0901234567")
        self.assertFalse(DoctorTimeOff.objects.exists())
        nine = f"{self.appointment_date:%Y-%m-%d}T09:00"
        nine_thirty = f"{self.appointment_date:%Y-%m-%d}T09:30"
        replacements = {
            "action": "resolve",
            f"replacement_{first.pk}": nine,
            f"replacement_{second.pk}": nine,
        }
        duplicate = self.client.post(url, {**leave, **replacements})
        self.assertContains(duplicate, "có giờ được chọn trùng")
        self.assertFalse(DoctorTimeOff.objects.exists())

        replacements[f"replacement_{second.pk}"] = nine_thirty
        booked = Appointment.objects.create(
            patient=second.patient, doctor=self.doctor, appt_date=self.appointment_date,
            appt_time="09:30",
        )
        stale = self.client.post(url, {**leave, **replacements})
        self.assertContains(stale, "Danh sách lịch hoặc giờ trống đã thay đổi")
        first.refresh_from_db()
        self.assertEqual(first.appt_time.strftime("%H:%M"), "08:00")
        self.assertFalse(DoctorTimeOff.objects.exists())
        booked.status = "Đã hủy"
        booked.save(update_fields=["status"])

        self.assertRedirects(self.client.post(url, {**leave, **replacements}), url)
        self.assertTrue(DoctorTimeOff.objects.filter(doctor=self.doctor, date=self.appointment_date).exists())
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, "Đã xác nhận")
        self.assertEqual(first.appt_time.strftime("%H:%M"), "09:00")
        self.assertEqual(second.appt_time.strftime("%H:%M"), "09:30")
        self.assertEqual(available_slots(self.doctor, self.appointment_date), [])
        self.assertEqual(AppointmentActivity.objects.filter(action="Đổi lịch do bác sĩ nghỉ").count(), 2)
        self.assertTrue(ClinicNotification.objects.filter(recipient=patient_user, appointment=first).exists())


class MonthlyPatientReportTests(TestCase):
    def test_counts_patients_by_local_month_boundaries(self):
        patients = [
            Patient.objects.create(full_name="Before month"),
            Patient.objects.create(full_name="In month"),
            Patient.objects.create(full_name="Next month"),
        ]
        Patient.objects.filter(pk=patients[0].pk).update(
            created_at=timezone.make_aware(datetime(2026, 10, 31, 16, 59))
        )
        Patient.objects.filter(pk=patients[1].pk).update(
            created_at=timezone.make_aware(datetime(2026, 11, 1, 0, 0))
        )
        Patient.objects.filter(pk=patients[2].pk).update(
            created_at=timezone.make_aware(datetime(2026, 12, 1, 0, 0))
        )

        self.assertEqual(_new_patients_this_month(date(2026, 11, 1)), 1)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_reports_filter_appointments_revenue_and_service_usage_by_date(self):
        user = User.objects.create_user(username="report-admin", password="pass123")
        Profile.objects.create(user=user, role="admin")
        department = Department.objects.create(name="Report ENT")
        doctor = Doctor.objects.create(full_name="Report Doctor", department=department)
        service = Service.objects.create(name="Report Service", department=department, price=100)
        patient = Patient.objects.create(full_name="Report Patient")
        appointment = Appointment.objects.create(
            patient=patient,
            doctor=doctor,
            department=department,
            service=service,
            appt_date=date(2026, 11, 10),
            appt_time="09:00",
            status="Hoàn thành",
        )
        Invoice.objects.create(
            appointment=appointment,
            service=service,
            amount=100,
            status="Đã thanh toán",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("reports"), {
            "start_date": "10/11/2026",
            "end_date": "10/11/2026",
        })

        self.assertEqual(response.context["period_summary"]["appointments"], 1)
        self.assertEqual(response.context["start_date"], "10/11/2026")
        self.assertEqual(response.context["end_date"], "10/11/2026")
        self.assertEqual(response.context["period_summary"]["completed"], 1)
        self.assertEqual(response.context["period_summary"]["paid_revenue"], 100)
        self.assertEqual(response.context["services_by_usage"][0]["service__name"], "Report Service")
        self.assertEqual(response.context["doctor_workload"][0]["doctor__full_name"], "Report Doctor")


class PrescriptionInvoiceTests(TestCase):
    def setUp(self):
        self.patient = Patient.objects.create(full_name="Test Patient")
        self.appointment = Appointment.objects.create(
            patient=self.patient,
            appt_date=date(2026, 11, 2),
            appt_time="09:00",
        )
        self.medicine = Medicine.objects.create(
            name="Test medicine",
            price=1200,
            quantity=10,
        )
        Prescription.objects.create(
            appointment=self.appointment,
            medicines=json.dumps([{
                "medicine_id": self.medicine.pk,
                "name": self.medicine.name,
                "quantity": 2,
                "unit_price": 1500,
                "total_price": 3000,
            }]),
        )

    def test_prescription_prices_are_snapshotted_for_billing(self):
        self.medicine.price = 2000
        self.medicine.save(update_fields=["price"])

        self.assertEqual(
            _medicine_amounts_by_appointment([self.appointment])[self.appointment.pk],
            3000,
        )

    def test_staff_records_verified_insurance_and_only_bills_patient_balance(self):
        self.appointment.has_insurance = True
        self.appointment.insurance_number = "TEST-BHYT"
        self.appointment.save(update_fields=["has_insurance", "insurance_number"])
        user = User.objects.create_user(username="insurance-reception", password="test-password")
        Profile.objects.create(user=user, role="reception")
        self.client.force_login(user)

        response = self.client.post("/invoices/create/", {
            "appointment": self.appointment.pk,
            "amount": 10000,
            "status": "Chưa thanh toán",
            "payment_method": "cash",
            "insurance_status": "verified",
            "insurance_covered_amount": 4000,
        })

        self.assertEqual(response.status_code, 302)
        invoice = Invoice.objects.get(appointment=self.appointment)
        self.assertEqual(invoice.insurance_status, "verified")
        self.assertEqual(invoice.insurance_covered_amount, 4000)
        self.assertEqual(invoice.amount, 9000)
        self.assertEqual(invoice.insurance_verified_by, user)
        self.assertIsNotNone(invoice.insurance_verified_at)

    def test_reception_can_add_insurance_card_when_creating_invoice(self):
        user = User.objects.create_user(username="insurance-at-counter")
        Profile.objects.create(user=user, role="reception")
        self.client.force_login(user)
        data = {
            "appointment": self.appointment.pk,
            "amount": 10000,
            "status": "Chưa thanh toán",
            "insurance_status": "verified",
            "insurance_covered_amount": 4000,
        }
        self.client.post(reverse("invoice_create"), data)
        self.assertFalse(Invoice.objects.filter(appointment=self.appointment).exists())

        self.client.post(reverse("invoice_create"), {**data, "insurance_card_number": "TEST-BHYT"})
        self.appointment.refresh_from_db()
        self.assertTrue(self.appointment.has_insurance)
        self.assertEqual(self.appointment.insurance_number, "TEST-BHYT")
        invoice = Invoice.objects.get(appointment=self.appointment)
        self.assertEqual(invoice.amount, 9000)
        self.assertEqual(invoice.insurance_verified_by, user)

    def test_insurance_coverage_cannot_exceed_invoice_total(self):
        self.appointment.has_insurance = True
        self.appointment.save(update_fields=["has_insurance"])
        user = User.objects.create_user(username="insurance-reception", password="test-password")
        Profile.objects.create(user=user, role="reception")
        self.client.force_login(user)

        self.client.post("/invoices/create/", {
            "appointment": self.appointment.pk,
            "amount": 1000,
            "status": "Chưa thanh toán",
            "payment_method": "cash",
            "insurance_status": "verified",
            "insurance_covered_amount": 5000,
        })

        self.assertFalse(Invoice.objects.filter(appointment=self.appointment).exists())

    def test_pending_insurance_cannot_have_coverage_amount(self):
        self.appointment.has_insurance = True
        self.appointment.save(update_fields=["has_insurance"])
        user = User.objects.create_user(username="insurance-reception", password="test-password")
        Profile.objects.create(user=user, role="reception")
        self.client.force_login(user)

        self.client.post("/invoices/create/", {
            "appointment": self.appointment.pk,
            "amount": 10000,
            "status": "Chưa thanh toán",
            "payment_method": "cash",
            "insurance_status": "pending",
            "insurance_covered_amount": 1000,
        })

        self.assertFalse(Invoice.objects.filter(appointment=self.appointment).exists())

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_invoice_adds_prescription_cost_to_service_amount(self):
        user = User.objects.create_user(username="reception", password="test-password")
        Profile.objects.create(user=user, role="reception")
        self.client.force_login(user)

        response = self.client.post("/invoices/create/", {
            "appointment": self.appointment.pk,
            "amount": 10000,
            "status": "Chưa thanh toán",
            "payment_method": "cash",
        })

        self.assertEqual(response.status_code, 302)
        invoice = Invoice.objects.get(appointment=self.appointment)
        self.assertEqual(invoice.service_amount, 10000)
        self.assertEqual(invoice.medicine_amount, 3000)
        self.assertEqual(invoice.amount, 13000)
        self.assertEqual(invoice.status, "Chưa thanh toán")

        self.client.post("/invoices/create/", {
            "appointment": self.appointment.pk,
            "amount": 500,
            "status": "Chưa thanh toán",
            "payment_method": "cash",
        })
        second_invoice = Invoice.objects.exclude(pk=invoice.pk).get()
        self.assertEqual(second_invoice.medicine_amount, 0)
        self.assertEqual(second_invoice.amount, 500)
        invoice_list_response = self.client.get("/invoices/")
        self.assertContains(invoice_list_response, "Thuốc: 3000 đ")

    def test_prescription_saves_unit_price_and_deducts_requested_quantity(self):
        Prescription.objects.filter(appointment=self.appointment).delete()
        user = User.objects.create_user(username="doctor", password="test-password")
        Profile.objects.create(user=user, role="doctor")
        department, _ = Department.objects.get_or_create(name="Tai")
        doctor = Doctor.objects.create(user=user, full_name="Prescription doctor", department=department)
        self.appointment.doctor = doctor
        self.appointment.department = department
        self.appointment.status = "Đã xác nhận"
        self.appointment.save(update_fields=["doctor", "department", "status"])
        self.client.force_login(user)

        response = self.client.post("/prescriptions/create/", {
            "appointment": self.appointment.pk,
            "diagnosis": "Prescription diagnosis",
            "med_id": [str(self.medicine.pk)],
            "med_qty": ["3"],
        })

        self.assertEqual(response.status_code, 302)
        prescription = Prescription.objects.get(appointment=self.appointment)
        medicine_item = json.loads(prescription.medicines)[0]
        self.assertEqual(medicine_item["unit_price"], self.medicine.price)
        self.assertEqual(medicine_item["total_price"], self.medicine.price * 3)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.diagnosis, "Prescription diagnosis")
        self.assertEqual(self.appointment.status, "Hoàn thành")
        self.medicine.refresh_from_db()
        self.assertEqual(self.medicine.quantity, 7)

    def test_prescription_that_drops_stock_to_threshold_notifies_admin(self):
        Prescription.objects.filter(appointment=self.appointment).delete()
        self.medicine.quantity = 7
        self.medicine.save(update_fields=["quantity"])
        admin_user = User.objects.create_user(
            username="stock-alert-admin",
            password="test-password",
        )
        doctor_user = User.objects.create_user(
            username="stock-alert-doctor",
            password="test-password",
        )
        Profile.objects.create(user=admin_user, role="admin")
        Profile.objects.create(user=doctor_user, role="doctor")
        doctor = Doctor.objects.create(user=doctor_user, full_name="Stock alert doctor")
        self.appointment.doctor = doctor
        self.appointment.status = "Đã xác nhận"
        self.appointment.save(update_fields=["doctor", "status"])
        self.client.force_login(doctor_user)

        self.client.post("/prescriptions/create/", {
            "appointment": self.appointment.pk,
            "diagnosis": "",
            "med_id": [str(self.medicine.pk)],
            "med_qty": ["3"],
        })

        notification = ClinicNotification.objects.get(
            recipient=admin_user,
            title="Thuốc sắp hết",
        )
        self.assertIn(self.medicine.name, notification.message)
        self.assertIn("4", notification.message)


class AdminOperationalNotificationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="ops-admin",
            password="test-password",
        )
        self.other_admin = User.objects.create_user(
            username="ops-other-admin",
            password="test-password",
        )
        Profile.objects.create(user=self.admin, role="admin")
        Profile.objects.create(user=self.other_admin, role="admin")

    def test_inventory_alerts_cover_low_stock_and_expiring_medicines_once(self):
        today = timezone.localdate()
        low_stock = Medicine.objects.create(
            name="Low stock item",
            quantity=3,
            expiry_date=today + timedelta(days=100),
        )
        expiring = Medicine.objects.create(
            name="Expiring item",
            quantity=20,
            expiry_date=today + timedelta(days=10),
        )

        _sync_admin_medicine_alerts()
        _sync_admin_medicine_alerts()

        self.assertEqual(
            ClinicNotification.objects.filter(
                recipient=self.admin,
                title="Thuốc sắp hết",
            ).count(),
            1,
        )
        self.assertEqual(
            ClinicNotification.objects.filter(
                recipient=self.other_admin,
                title="Thuốc sắp hết hạn",
            ).count(),
            1,
        )

        low_stock.quantity = 8
        low_stock.save(update_fields=["quantity"])
        _sync_admin_medicine_alerts()
        low_stock.quantity = 4
        low_stock.save(update_fields=["quantity"])
        _sync_admin_medicine_alerts()
        self.assertEqual(
            ClinicNotification.objects.filter(
                recipient=self.admin,
                title="Thuốc sắp hết",
            ).count(),
            2,
        )
        self.assertTrue(expiring.expiry_date <= today + timedelta(days=30))

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_inventory_alert_is_created_for_createsuperuser_admin_on_medicine_page(self):
        superuser = User.objects.create_superuser(
            username="inventory-superuser",
            email="inventory-superuser@example.com",
            password="test-password",
        )
        medicine = Medicine.objects.create(name="Low stock medicine", quantity=4)
        self.client.force_login(superuser)

        response = self.client.get(reverse("medicine_list"))

        self.assertEqual(response.status_code, 200)
        notification = ClinicNotification.objects.get(
            recipient=superuser,
            dedupe_key=f"medicine-low-stock:{medicine.pk}:{superuser.pk}",
        )
        self.assertIn("còn 4", notification.message)
        notification_response = self.client.get(reverse("notification_list"))
        self.assertContains(notification_response, "Thuốc sắp hết")
        self.assertContains(notification_response, "còn 4")

    def test_staff_account_creation_and_removal_notify_other_admins(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("staff_create"), {
            "full_name": "Reception Staff",
            "username": "new-reception-staff",
            "password": "test-password",
            "role": "reception",
            "phone": "",
            "email": "",
        })

        staff_user = User.objects.get(username="new-reception-staff")
        self.assertTrue(ClinicNotification.objects.filter(
            recipient=self.other_admin,
            title="Tài khoản nhân viên mới",
            message__contains="Reception Staff",
        ).exists())
        self.assertFalse(ClinicNotification.objects.filter(
            recipient=self.admin,
            title="Tài khoản nhân viên mới",
        ).exists())

        profile = Profile.objects.get(user=staff_user)
        self.client.post(reverse("staff_delete", args=[profile.pk]))
        self.assertTrue(ClinicNotification.objects.filter(
            recipient=self.other_admin,
            title="Tài khoản nhân viên đã bị xóa",
            message__contains="Reception Staff",
        ).exists())


class ChatServiceRecommendationTests(TestCase):
    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_public_chat_shows_quick_choices_and_allows_booking_without_chat(self):
        response = self.client.get(reverse("public_chat"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Đặt lịch khám")
        self.assertContains(response, "Xem dịch vụ & giá")
        self.assertContains(response, "Tư vấn triệu chứng")

    @patch("chatbot.views.gemini_reply")
    def test_chat_compares_services_using_saved_catalog_facts(self, gemini_reply):
        department, _ = Department.objects.get_or_create(name="Tai")
        Service.objects.create(
            name="Khám Tai tổng quát",
            department=department,
            price=150000,
            description="Khám ban đầu các vấn đề về tai.",
        )
        Service.objects.create(
            name="Nội soi Tai",
            department=department,
            price=250000,
            description="Quan sát ống tai bằng thiết bị chuyên dụng.",
        )

        response = self.client.post(
            reverse("chat_message"),
            data=json.dumps({"message": "So sánh các dịch vụ khám tai", "history": []}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mode"], "clinic-info")
        services = response.json()["clinicInfo"][0]["items"]
        service_names = {item["name"] for item in services}
        self.assertTrue({"Khám Tai tổng quát", "Nội soi Tai"}.issubset(service_names))
        self.assertEqual(services[0]["department"], "Tai")
        gemini_reply.assert_not_called()

    @patch("chatbot.views.gemini_reply")
    def test_chat_looks_up_doctor_schedule_from_database(self, gemini_reply):
        department, _ = Department.objects.get_or_create(name="Mũi")
        Doctor.objects.create(
            full_name="Bác sĩ Nguyễn An",
            department=department,
            work_days="T2,T4,T6",
            work_hours="08:00 - 12:00",
        )

        response = self.client.post(
            reverse("chat_message"),
            data=json.dumps({"message": "Bác sĩ nào khám mũi và lịch làm việc?", "history": []}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mode"], "clinic-info")
        doctor_group = next(
            group for group in response.json()["clinicInfo"] if group["type"] == "doctor"
        )
        self.assertEqual(doctor_group["items"][0]["name"], "Bác sĩ Nguyễn An")
        self.assertEqual(doctor_group["items"][0]["work_days"], "T2,T4,T6")
        self.assertEqual(doctor_group["items"][0]["work_hours"], "08:00 - 12:00")
        gemini_reply.assert_not_called()

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    @patch("chatbot.views.gemini_reply")
    def test_chat_uses_public_booking_availability(self, gemini_reply):
        tomorrow = timezone.localdate() + timedelta(days=1)
        weekday = "CN" if tomorrow.weekday() == 6 else f"T{tomorrow.weekday() + 2}"
        department, _ = Department.objects.get_or_create(name="Tai")
        doctor = Doctor.objects.create(
            full_name="BS. Trần Minh Hòa", department=department,
            work_days=weekday, work_hours="08:00 - 10:00",
        )
        Appointment.objects.create(
            patient=Patient.objects.create(full_name="Đặt trước"), doctor=doctor,
            appt_date=tomorrow, appt_time="08:00", status="Chờ xác nhận",
        )
        DoctorTimeOff.objects.create(
            doctor=doctor, date=tomorrow, start_time="08:30", end_time="09:00",
        )
        chat = self.client.post(reverse("chat_message"), data=json.dumps({
            "message": "Ngày mai bác sĩ Hòa còn trống lúc nào?",
        }), content_type="application/json").json()
        slots = self.client.get(reverse("public_available_slots"), {
            "date": tomorrow.isoformat(), "doctor": doctor.pk,
        }).json()["slots"]
        self.assertEqual(chat["mode"], "availability")
        item = chat["clinicInfo"][0]["items"][0]
        self.assertEqual(item["slots"], slots)
        self.assertEqual(slots, ["09:00", "09:30"])
        page = self.client.get(item["url"])
        self.assertEqual(page.context["form"].initial["doctor"], doctor)
        self.assertEqual(page.context["form"].initial["appt_date"], tomorrow)
        gemini_reply.assert_not_called()

    @patch("chatbot.views.gemini_reply")
    def test_booking_request_goes_to_booking_without_requesting_symptoms(self, gemini_reply):
        response = self.client.post(
            reverse("chat_message"),
            data=json.dumps({"message": "tôi muốn đặt lịch khám", "history": []}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mode"], "booking")
        self.assertTrue(response.json()["canBook"])
        self.assertIn("đặt lịch ngay", response.json()["reply"].lower())
        self.assertIn("không cần mô tả triệu chứng", response.json()["reply"].lower())
        gemini_reply.assert_not_called()

    @patch("chatbot.views.gemini_reply", return_value=None)
    def test_chat_recommends_general_service_without_prescribing_endoscopy(self, _gemini_reply):
        department, _ = Department.objects.get_or_create(name="Họng")
        general_service = Service.objects.create(
            name="Khám Họng tổng quát",
            department=department,
            price=150000,
        )
        endoscopy_service = Service.objects.create(
            name="Nội soi Họng - Thanh quản",
            department=department,
            price=250000,
        )

        response = self.client.post(
            reverse("chat_message"),
            data=json.dumps({"message": "Tôi bị đau họng", "history": []}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        services = response.json()["serviceSuggestions"]
        service_by_id = {service["id"]: service for service in services}
        self.assertTrue(service_by_id[general_service.pk]["recommended"])
        self.assertFalse(service_by_id[endoscopy_service.pk]["recommended"])


class AppointmentWorkflowTests(TestCase):
    def setUp(self):
        self.department, _ = Department.objects.get_or_create(name="Tai")
        self.doctor_user = User.objects.create_user(username="workflow-doctor", password="pass123")
        Profile.objects.create(user=self.doctor_user, role="doctor")
        appointment_date = date.today() + timedelta(days=7)
        work_day = "CN" if appointment_date.weekday() == 6 else f"T{appointment_date.weekday() + 2}"
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            full_name="Dr. Workflow",
            department=self.department,
            work_days=work_day,
            work_hours="08:00 - 10:00",
        )
        self.patient_user = User.objects.create_user(username="workflow-patient", password="pass123")
        Profile.objects.create(user=self.patient_user, role="patient")
        self.patient = Patient.objects.create(
            user=self.patient_user,
            full_name="Workflow Patient",
            phone="0901234567",
            dob=date(1990, 5, 6),
        )
        self.appointment = Appointment.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            department=self.department,
            appt_date=appointment_date,
            appt_time="09:00",
            status="Chờ xác nhận",
        )

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_activity_log_handles_entries_without_actor(self):
        AppointmentActivity.objects.create(
            appointment=self.appointment,
            actor=None,
            action="Đặt lịch trực tuyến",
        )
        admin_user = User.objects.create_user(
            username="activity-log-admin",
            password="test-password",
        )
        Profile.objects.create(user=admin_user, role="admin")
        self.client.force_login(admin_user)

        response = self.client.get(reverse("activity_log"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Khách đặt lịch")

    def test_reception_rescheduling_notifies_admin(self):
        reception_user = User.objects.create_user(
            username="appointment-reschedule-reception",
            password="test-password",
        )
        admin_user = User.objects.create_user(
            username="appointment-reschedule-admin",
            password="test-password",
        )
        Profile.objects.create(user=reception_user, role="reception")
        Profile.objects.create(user=admin_user, role="admin")
        self.client.force_login(reception_user)
        new_date = self.appointment.appt_date + timedelta(days=7)

        self.client.post(reverse("appointment_edit", args=[self.appointment.pk]), {
            "patient": self.patient.pk,
            "doctor": self.doctor.pk,
            "department": self.department.pk,
            "appt_date": new_date.strftime("%d/%m/%Y"),
            "appt_time": "09:00",
            "symptom_note": "",
            "status": "Chờ xác nhận",
        })

        notification = ClinicNotification.objects.get(
            recipient=admin_user,
            appointment=self.appointment,
            title="Lịch khám đã được thay đổi",
        )
        self.assertIn(new_date.strftime("%d/%m/%Y"), notification.message)

    def test_reception_cancellation_notifies_admin(self):
        reception_user = User.objects.create_user(
            username="appointment-cancel-reception",
            password="test-password",
        )
        admin_user = User.objects.create_user(
            username="appointment-cancel-admin",
            password="test-password",
        )
        Profile.objects.create(user=reception_user, role="reception")
        Profile.objects.create(user=admin_user, role="admin")
        self.client.force_login(reception_user)

        self.client.post(
            reverse("appointment_status_update", args=[self.appointment.pk]),
            {"status": "Đã hủy"},
        )

        notification = ClinicNotification.objects.get(
            recipient=admin_user,
            appointment=self.appointment,
            title="Lịch khám đã bị hủy",
        )
        self.assertIn(self.patient.full_name, notification.message)

    def test_reception_can_confirm_and_cancel_through_edit_form(self):
        reception_user = User.objects.create_user(username="workflow-reception", password="pass123")
        Profile.objects.create(user=reception_user, role="reception")
        self.client.force_login(reception_user)
        edit_url = reverse("appointment_edit", args=[self.appointment.pk])
        self.client.post(edit_url, {
            "patient": self.patient.pk,
            "doctor": self.doctor.pk,
            "department": self.department.pk,
            "appt_date": self.appointment.appt_date.strftime("%d/%m/%Y"),
            "appt_time": "09:00",
            "symptom_note": "",
            "status": "Đã xác nhận",
        })
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, "Đã xác nhận")
        doctor_notification = ClinicNotification.objects.get(
            recipient=self.doctor_user,
            appointment=self.appointment,
            title="Lịch khám đã được xác nhận",
        )
        self.assertIn(self.patient.full_name, doctor_notification.message)

        self.client.post(edit_url, {
            "patient": self.patient.pk,
            "doctor": self.doctor.pk,
            "department": self.department.pk,
            "appt_date": self.appointment.appt_date.strftime("%d/%m/%Y"),
            "appt_time": "09:00",
            "symptom_note": "",
            "status": "Đã hủy",
        })
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, "Đã hủy")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_reception_status_is_in_edit_modal_not_inline_in_table(self):
        reception_user = User.objects.create_user(username="status-ui-reception", password="pass123")
        Profile.objects.create(user=reception_user, role="reception")
        self.client.force_login(reception_user)

        response = self.client.get(reverse("appointment_list"))

        self.assertContains(response, 'id="ea_status"')
        self.assertContains(response, '<option value="Chờ xác nhận">Chờ xác nhận</option>', html=True)
        self.assertContains(response, '<option value="Đã xác nhận">Đã xác nhận</option>', html=True)
        self.assertContains(response, '<option value="Đã hủy">Đã hủy</option>', html=True)
        self.assertNotContains(response, '<option value="Hoàn thành">')
        self.assertNotContains(response, "appointment_status_update")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_reception_status_change_is_logged_and_notifies_patient(self):
        reception_user = User.objects.create_user(username="audit-reception", password="pass123")
        Profile.objects.create(user=reception_user, role="reception")
        self.client.force_login(reception_user)

        self.client.post(
            reverse("appointment_status_update", args=[self.appointment.pk]),
            {"status": "Đã xác nhận"},
        )

        activity = AppointmentActivity.objects.get(appointment=self.appointment)
        notification = ClinicNotification.objects.get(
            recipient=self.patient_user,
            appointment=self.appointment,
        )
        self.assertEqual(activity.actor, reception_user)
        self.assertEqual(activity.action, "Cập nhật trạng thái")
        self.assertIn("Chờ xác nhận → Đã xác nhận", activity.details)
        self.assertEqual(notification.title, "Lịch khám đã được xác nhận")
        self.appointment.refresh_from_db()
        self.assertIn(self.appointment.appt_time.strftime("%H:%M"), notification.message)
        doctor_notification = ClinicNotification.objects.get(
            recipient=self.doctor_user,
            appointment=self.appointment,
            title="Lịch khám đã được xác nhận",
        )
        self.assertIn(self.patient.full_name, doctor_notification.message)

        self.client.force_login(self.doctor_user)
        doctor_response = self.client.get(reverse("notification_list"))
        self.assertContains(doctor_response, "Lịch khám đã được xác nhận")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_users_can_mark_only_their_own_notifications_read(self):
        notification = ClinicNotification.objects.create(
            recipient=self.patient_user,
            appointment=self.appointment,
            title="Appointment update",
            message="Your appointment changed.",
        )
        other_user = User.objects.create_user(username="other-notification-user", password="pass123")
        other_notification = ClinicNotification.objects.create(
            recipient=other_user,
            appointment=self.appointment,
            title="Private notification",
            message="Private",
        )
        self.client.force_login(self.patient_user)

        response = self.client.get(reverse("notification_list"))
        self.assertContains(response, "Appointment update")
        self.assertNotContains(response, "Private notification")

        self.client.post(reverse("notification_list"), {"notification_id": other_notification.pk})
        other_notification.refresh_from_db()
        self.assertIsNone(other_notification.read_at)

        self.client.post(reverse("notification_list"), {"notification_id": notification.pk})
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

        staff_user = User.objects.create_user(username="notification-admin", password="pass123")
        Profile.objects.create(user=staff_user, role="admin")
        self.client.force_login(staff_user)
        staff_response = self.client.get(reverse("notification_list"))
        self.assertContains(staff_response, "Thông báo")

    def test_doctor_is_forbidden_from_confirming_appointment(self):
        self.client.force_login(self.doctor_user)
        response = self.client.post(reverse("appointment_exam", args=[self.appointment.pk]), {
            "diagnosis": "",
            "treatment": "",
            "status": "Đã xác nhận",
        })
        self.assertEqual(response.status_code, 302)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, "Chờ xác nhận")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_doctor_can_confirm_then_complete_and_exam_is_visible_to_patient(self):
        self.assertIn("status", ExamForm().fields)
        self.client.force_login(self.doctor_user)
        exam_url = reverse("appointment_exam", args=[self.appointment.pk])

        self.client.post(exam_url, {
            "diagnosis": "",
            "treatment": "",
            "status": "Đã xác nhận",
        })
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, "Chờ xác nhận")

        self.client.post(exam_url, {
            "diagnosis": "Acute otitis",
            "treatment": "Follow-up in one week",
            "status": "Hoàn thành",
        })
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, "Hoàn thành")
        self.assertEqual(self.appointment.diagnosis, "Acute otitis")
        self.assertEqual(self.appointment.treatment, "Follow-up in one week")

        self.client.force_login(self.patient_user)
        response = self.client.post(reverse("patient_home"), {
            "action": "search_history",
            "full_name": "Workflow Patient",
            "phone": "0901234567",
            "dob": "06/05/1990",
        })
        self.assertContains(response, "Acute otitis")
        self.assertContains(response, "Follow-up in one week")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_doctor_exam_form_has_completion_but_not_confirmation_status(self):
        self.client.force_login(self.doctor_user)

        response = self.client.get(reverse("appointment_list"))

        self.assertContains(response, 'id="ex_status"')
        self.assertContains(response, '<option value="Hoàn thành">Hoàn thành</option>', html=True)
        self.assertNotContains(response, '<option value="Đã xác nhận">')

    def test_doctor_can_complete_unconfirmed_appointment(self):
        self.client.force_login(self.doctor_user)
        self.client.post(reverse("appointment_exam", args=[self.appointment.pk]), {
            "diagnosis": "Direct doctor diagnosis",
            "treatment": "Direct doctor treatment",
            "status": "Hoàn thành",
        })

        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, "Hoàn thành")
        self.assertEqual(self.appointment.diagnosis, "Direct doctor diagnosis")
        self.assertEqual(self.appointment.treatment, "Direct doctor treatment")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_existing_prescription_diagnosis_is_shown_in_patient_appointment_history(self):
        self.appointment.status = "Hoàn thành"
        self.appointment.save(update_fields=["status"])
        Prescription.objects.create(
            appointment=self.appointment,
            diagnosis="Diagnosis recorded on old prescription",
        )
        self.client.force_login(self.patient_user)

        response = self.client.post(reverse("patient_home"), {
            "action": "search_history",
            "full_name": "Workflow Patient",
            "phone": "0901234567",
            "dob": "06/05/1990",
        })

        self.assertContains(response, "Diagnosis recorded on old prescription")


class PatientBookingHistoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="history-patient", password="test-password")
        Profile.objects.create(user=self.user, role="patient")
        self.account_patient = Patient.objects.create(
            user=self.user,
            full_name="Nguyen Thi An",
            phone="0901234567",
            dob=date(1990, 5, 6),
        )
        self.guest_patient = Patient.objects.create(
            full_name="Nguyen Thi An",
            phone="0901234567",
            dob=date(1990, 5, 6),
        )
        self.guest_appointment = Appointment.objects.create(
            patient=self.guest_patient,
            appt_date=date(2026, 11, 10),
            appt_time="09:00",
            symptom_note="Guest booking symptom",
        )

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_patient_can_link_full_booking_url_with_matching_phone(self):
        self.client.force_login(self.user)
        department, _ = Department.objects.get_or_create(name="Tai")
        doctor = Doctor.objects.create(
            full_name="Dr. Public Booking",
            department=department,
            phone="0900000000",
            email="doctor@example.com",
            work_days="T2,T4",
            work_hours="08:00 - 12:00",
        )
        self.guest_appointment.doctor = doctor
        self.guest_appointment.department = department
        self.guest_appointment.save(update_fields=["doctor", "department"])
        booking_link = "http://localhost" + reverse(
            "public_booking_confirmation",
            kwargs={"public_reference": self.guest_appointment.public_reference},
        )

        response = self.client.post(reverse("patient_claim_booking"), {
            "booking_reference": booking_link,
            "phone": "+84 901 234 567",
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("patient_home"))
        self.guest_appointment.refresh_from_db()
        self.assertEqual(self.guest_appointment.patient_id, self.account_patient.pk)
        page = self.client.get(reverse("patient_home"))
        self.assertContains(page, "Lịch đang chờ khám / tiếp nhận")
        self.assertContains(page, "Dr. Public Booking")
        self.assertContains(page, "doctor@example.com")
        self.assertContains(page, self.guest_appointment.booking_code)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_patient_can_link_using_short_code_after_opening_confirmation(self):
        appointment = self.guest_appointment
        self.client.force_login(self.user)
        link_url = reverse("patient_claim_booking")
        code = appointment.booking_code
        self.assertEqual(code, f"AT-{appointment.pk:04d}")
        self.client.post(link_url, {
            "booking_reference": code, "phone": self.account_patient.phone,
        })
        appointment.refresh_from_db()
        self.assertEqual(appointment.patient_id, self.guest_patient.pk)
        confirmation = self.client.get(reverse("public_booking_confirmation", args=[appointment.public_reference]))
        self.assertContains(confirmation, code)
        self.client.post(link_url, {
            "booking_reference": code.lower(), "phone": self.account_patient.phone,
        })
        appointment.refresh_from_db()
        self.assertEqual(appointment.patient_id, self.account_patient.pk)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_linking_restores_confirmation_and_move_with_distinct_times(self):
        appointment = self.guest_appointment
        AppointmentActivity.objects.create(
            appointment=appointment, action="Cập nhật lịch khám",
            details="Trạng thái: Chờ xác nhận → Đã xác nhận.",
        )
        AppointmentActivity.objects.create(
            appointment=appointment, action="Đổi lịch do bác sĩ nghỉ",
            details="Lịch khám được chuyển từ 10/11/2026 lúc 09:00 sang 10/11/2026 lúc 11:30 do bác sĩ nghỉ.",
        )
        appointment.status = "Đã xác nhận"
        appointment.appt_time = "11:30"
        appointment.save(update_fields=["status", "appt_time"])
        self.client.force_login(self.user)
        self.client.post(reverse("patient_claim_booking"), {
            "booking_reference": str(appointment.public_reference),
            "phone": self.account_patient.phone,
        })
        self.client.get(reverse("patient_home"))
        page = self.client.get(reverse("notification_list"))
        self.assertContains(page, "Lịch khám đã được xác nhận")
        self.assertContains(page, "Lịch khám đã được đổi")
        notifications = list(ClinicNotification.objects.filter(
            recipient=self.user, appointment=appointment,
        ).exclude(title="Liên kết lịch thành công").order_by("pk"))
        self.assertEqual(len(notifications), 2)
        self.assertIn("09:00", notifications[0].message)
        self.assertNotIn("11:30", notifications[0].message)
        self.assertIn("09:00", notifications[1].message)
        self.assertIn("11:30", notifications[1].message)

    def test_patient_cannot_link_booking_with_wrong_phone(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("patient_claim_booking"), {
            "booking_reference": str(self.guest_appointment.public_reference),
            "phone": "0911111111",
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("patient_home"))
        self.guest_appointment.refresh_from_db()
        self.assertEqual(self.guest_appointment.patient_id, self.guest_patient.pk)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_patient_receives_one_in_app_reminder_within_24_hours(self):
        reminder_time = timezone.localtime() + timedelta(hours=2)
        self.guest_appointment.patient = self.account_patient
        self.guest_appointment.status = "Đã xác nhận"
        self.guest_appointment.appt_date = reminder_time.date()
        self.guest_appointment.appt_time = reminder_time.time().replace(second=0, microsecond=0)
        self.guest_appointment.save(update_fields=["patient", "status", "appt_date", "appt_time"])
        self.client.force_login(self.user)

        self.client.get(reverse("patient_home"))
        self.client.get(reverse("patient_home"))

        reminders = ClinicNotification.objects.filter(
            recipient=self.user,
            appointment=self.guest_appointment,
            title="Nhắc lịch khám trong 24 giờ tới",
        )
        self.assertEqual(reminders.count(), 1)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_public_booking_retains_insurance_from_booking_to_invoice(self):
        reception_user = User.objects.create_user(username="booking-reception", password="pass123")
        Profile.objects.create(user=reception_user, role="reception")
        department, _ = Department.objects.get_or_create(name="Tai")
        service = Service.objects.create(
            name="Khám Tai tổng quát",
            department=department,
            price=150000,
        )
        appointment_date = date.today() + timedelta(days=1)
        work_day = "CN" if appointment_date.weekday() == 6 else f"T{appointment_date.weekday() + 2}"
        doctor = Doctor.objects.create(
            full_name="Dr. Test",
            department=department,
            work_days=work_day,
            work_hours="08:00 - 09:00",
        )

        response = self.client.post(reverse("public_booking"), {
            "full_name": "Guest Patient",
            "phone": "0907654321",
            "email": "",
            "dob": "",
            "gender": "",
            "department": department.pk,
            "service": service.pk,
            "doctor": doctor.pk,
            "appt_date": appointment_date.strftime("%d/%m/%Y"),
            "appt_time": "08:00",
            "allergies_at_booking": "",
            "medical_history_at_booking": "",
            "current_medications": "",
            "insurance_type": "insurance",
            "insurance_number": "TEST-BOOKING-BHYT",
        })

        self.assertEqual(response.status_code, 302)
        appointment = Appointment.objects.get(patient__phone="0907654321")
        self.assertEqual(appointment.status, "Chờ xác nhận")
        self.assertIsNone(appointment.patient.user_id)
        self.assertEqual(appointment.service, service)
        self.assertTrue(appointment.has_insurance)
        self.assertTrue(
            AppointmentActivity.objects.filter(
                appointment=appointment,
                action="Đặt lịch trực tuyến",
            ).exists()
        )
        self.assertTrue(
            ClinicNotification.objects.filter(
                recipient=reception_user,
                appointment=appointment,
                title="Có lịch khám mới",
            ).exists()
        )
        self.account_patient.phone = appointment.patient.phone
        self.account_patient.save(update_fields=["phone"])
        self.client.force_login(self.user)
        self.client.post(reverse("patient_claim_booking"), {
            "booking_reference": str(appointment.public_reference),
            "phone": self.account_patient.phone,
        })
        appointment.refresh_from_db()
        self.assertEqual(appointment.patient_id, self.account_patient.pk)
        self.assertTrue(appointment.has_insurance)
        self.assertEqual(appointment.insurance_number, "TEST-BOOKING-BHYT")
        self.client.force_login(reception_user)
        invoice_page = self.client.get(reverse("invoice_list"))
        self.assertContains(invoice_page, 'data-has-insurance="true" data-insurance-number="TEST-BOOKING-BHYT"')

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_repeat_public_bookings_reuse_guest_patient_profile(self):
        department = Department.objects.create(name="Tai")
        service = Service.objects.create(
            name="Khám Tai tổng quát",
            department=department,
            price=150000,
        )
        appointment_date = date.today() + timedelta(days=1)
        work_day = "CN" if appointment_date.weekday() == 6 else f"T{appointment_date.weekday() + 2}"
        doctor = Doctor.objects.create(
            full_name="Dr. Repeat Booking",
            department=department,
            work_days=work_day,
            work_hours="08:00 - 09:00",
        )
        booking_data = {
            "full_name": "Nguyễn Hoài Nam",
            "phone": "0372062484",
            "email": "",
            "dob": "16/05/2004",
            "gender": "Nam",
            "department": department.pk,
            "service": service.pk,
            "doctor": doctor.pk,
            "appt_date": appointment_date.strftime("%d/%m/%Y"),
            "allergies_at_booking": "",
            "medical_history_at_booking": "",
            "current_medications": "",
            "insurance_type": "self_pay",
            "insurance_number": "",
        }

        first_response = self.client.post(
            reverse("public_booking"),
            {**booking_data, "appt_time": "08:00"},
        )
        second_response = self.client.post(
            reverse("public_booking"),
            {**booking_data, "appt_time": "08:30"},
        )

        self.assertEqual(first_response.status_code, 302)
        self.assertEqual(second_response.status_code, 302)
        self.assertEqual(Patient.objects.filter(phone="0372062484").count(), 1)
        appointments = Appointment.objects.filter(patient__phone="0372062484")
        self.assertEqual(appointments.count(), 2)
        self.assertEqual(appointments.values("patient_id").distinct().count(), 1)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_booking_prefills_service_and_department_from_service_link(self):
        department, _ = Department.objects.get_or_create(name="Mũi")
        service = Service.objects.create(
            name="Khám Mũi tổng quát",
            department=department,
            price=150000,
        )

        response = self.client.get(reverse("public_booking"), {"service": service.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(str(response.context["form"]["service"].value()), str(service.pk))
        self.assertEqual(str(response.context["form"]["department"].value()), str(department.pk))

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_booking_rejects_service_from_another_department(self):
        department, _ = Department.objects.get_or_create(name="Tai")
        other_department, _ = Department.objects.get_or_create(name="Mũi")
        service = Service.objects.create(
            name="Khám Mũi tổng quát",
            department=other_department,
            price=150000,
        )
        appointment_date = date.today() + timedelta(days=1)
        work_day = "CN" if appointment_date.weekday() == 6 else f"T{appointment_date.weekday() + 2}"
        doctor = Doctor.objects.create(
            full_name="Dr. Test",
            department=department,
            work_days=work_day,
            work_hours="08:00 - 09:00",
        )

        response = self.client.post(reverse("public_booking"), {
            "full_name": "Guest Patient",
            "phone": "0907654321",
            "email": "",
            "dob": "",
            "gender": "",
            "department": department.pk,
            "service": service.pk,
            "doctor": doctor.pk,
            "appt_date": appointment_date.strftime("%d/%m/%Y"),
            "appt_time": "08:00",
            "symptom_note": "Test symptoms",
            "allergies_at_booking": "",
            "medical_history_at_booking": "",
            "current_medications": "",
            "insurance_type": "self_pay",
            "insurance_number": "",
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Appointment.objects.filter(patient__phone="0907654321").exists())
        self.assertContains(response, "Dịch vụ không thuộc chuyên khoa đã chọn.")

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_history_search_only_shows_authenticated_patients_records(self):
        self.guest_appointment.patient = self.account_patient
        self.guest_appointment.status = "Hoàn thành"
        self.guest_appointment.diagnosis = "Own diagnosis"
        self.guest_appointment.treatment = "Own treatment plan"
        department, _ = Department.objects.get_or_create(name="Tai")
        doctor = Doctor.objects.create(
            full_name="Dr. History",
            department=department,
            phone="0901111111",
            email="history@example.com",
            work_days="T3",
            work_hours="09:00 - 12:00",
        )
        self.guest_appointment.doctor = doctor
        self.guest_appointment.department = department
        self.guest_appointment.symptom_note = "Đau tai"
        self.guest_appointment.save(update_fields=[
            "patient", "status", "diagnosis", "treatment", "doctor",
            "department", "symptom_note",
        ])
        Prescription.objects.create(
            appointment=self.guest_appointment,
            medicines=json.dumps([{
                "name": "Thuốc kiểm thử",
                "dose": "2 viên",
                "quantity": 2,
                "unit": "viên",
                "unit_price": 5000,
                "total_price": 10000,
            }], ensure_ascii=False),
        )
        other_patient = Patient.objects.create(
            full_name="Other Patient",
            phone="0909999999",
            dob=date(1988, 1, 2),
        )
        Appointment.objects.create(
            patient=other_patient,
            appt_date=date(2026, 11, 11),
            appt_time="10:00",
            diagnosis="Private other diagnosis",
        )
        self.client.force_login(self.user)

        hidden_response = self.client.get(reverse("patient_home"))
        self.assertNotContains(hidden_response, "Own diagnosis")
        self.assertNotContains(hidden_response, "Private other diagnosis")

        response = self.client.post(reverse("patient_home"), {
            "action": "search_history",
            "full_name": "Nguyen Thi An",
            "phone": "0901234567",
            "dob": "06/05/1990",
        })

        self.assertContains(response, "Own diagnosis")
        self.assertContains(response, "Own treatment plan")
        self.assertContains(response, "Dr. History")
        self.assertContains(response, "history@example.com")
        self.assertContains(response, "Đau tai")
        self.assertContains(response, "Thuốc kiểm thử")
        self.assertContains(response, "Đơn giá: 5000 đ")
        self.assertContains(response, "Thành tiền: 10000 đ")
        self.assertNotContains(response, "Private other diagnosis")

        refreshed_response = self.client.get(reverse("patient_home"))
        self.assertContains(refreshed_response, "Own diagnosis")
        self.assertContains(refreshed_response, "Own treatment plan")
        self.assertNotContains(refreshed_response, "Private other diagnosis")

        invalid_response = self.client.post(reverse("patient_home"), {
            "action": "search_history",
            "full_name": "Nguyen Thi An",
            "phone": "0900000000",
            "dob": "06/05/1990",
        })
        self.assertNotContains(invalid_response, "Own diagnosis")
