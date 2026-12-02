from datetime import time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Appointment, ClinicNotification, Doctor, Invoice, Patient, Prescription, Profile


class PrintDocumentTests(TestCase):
    def setUp(self):
        self.patient_user = self.make_user("patient")
        self.patient = Patient.objects.create(user=self.patient_user, full_name="Bệnh nhân A")
        self.doctor_user = self.make_user("doctor")
        doctor = Doctor.objects.create(user=self.doctor_user, full_name="Bác sĩ A")
        self.appointment = Appointment.objects.create(
            patient=self.patient, doctor=doctor, appt_date=timezone.localdate() - timedelta(days=1),
            appt_time=time(9), status="Hoàn thành", exam_result="Kết quả đã lưu",
        )
        self.prescription = Prescription.objects.create(
            appointment=self.appointment, diagnosis="Chẩn đoán trong đơn",
            medicines='[{"name":"Thuốc A","quantity":2,"directions":"Hướng dẫn đã lưu"}]',
        )
        self.invoice = Invoice.objects.create(
            appointment=self.appointment, service_amount=100000, medicine_amount=50000,
            insurance_status="verified", insurance_covered_amount=20000, amount=130000,
        )
        self.exam_url = reverse("exam_print", args=[self.appointment.pk])
        self.prescription_url = reverse("prescription_print", args=[self.prescription.pk])
        self.receipt_url = reverse("receipt_print", args=[self.invoice.pk])

    def make_user(self, role, username=None):
        user = User.objects.create_user(username=username or role)
        Profile.objects.create(user=user, role=role)
        return user

    def test_assigned_doctor_can_print_clinical_documents(self):
        self.client.force_login(self.doctor_user)
        self.assertContains(self.client.get(self.exam_url), "Chẩn đoán trong đơn")
        self.assertContains(self.client.get(self.prescription_url), "Hướng dẫn đã lưu")
        self.client.force_login(self.make_user("doctor", "other-doctor"))
        self.assertEqual(self.client.get(self.exam_url).status_code, 404)
        self.assertEqual(self.client.get(self.prescription_url).status_code, 404)

    def test_saved_exam_fields_appear_on_printout(self):
        self.client.force_login(self.doctor_user)
        exam_url = reverse("appointment_exam", args=[self.appointment.pk])
        result = "Nội dung khám lâm sàng đã cập nhật"
        note = "Lời dặn đã lưu\nTái khám ngày 01/12/2026"
        response = self.client.post(exam_url, {
            "exam_result": result,
            "diagnosis": "Chẩn đoán đã cập nhật",
            "treatment": "Hướng xử trí đã cập nhật",
            "doctor_note": note,
            "status": "Hoàn thành",
        })
        self.assertRedirects(response, reverse("appointment_list"), fetch_redirect_response=False)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.exam_result, result)
        self.assertEqual(self.appointment.doctor_note, note)
        printout = self.client.get(self.exam_url)
        self.assertContains(printout, result)
        self.assertContains(printout, "Lời dặn đã lưu<br>Tái khám ngày 01/12/2026")

    def test_doctor_completion_notifies_only_active_receptionists_once(self):
        receptionist = self.make_user("reception")
        inactive = self.make_user("reception", "inactive-reception")
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        self.client.force_login(self.doctor_user)
        exam_url = reverse("appointment_exam", args=[self.appointment.pk])
        notifications = ClinicNotification.objects.filter(
            appointment=self.appointment, title="Lượt khám đã hoàn thành",
        )
        self.client.post(exam_url, {"status": "Đã hủy"})
        self.assertFalse(notifications.exists())
        self.client.post(exam_url, {"status": "Hoàn thành"})
        self.client.post(exam_url, {"status": "Hoàn thành"})
        notification = notifications.get()
        self.assertEqual(notification.recipient, receptionist)
        self.assertIsNone(notification.read_at)
        self.assertIn(self.patient.full_name, notification.message)
        self.assertIn("09:00", notification.message)

    def test_receipt_requires_confirmed_payment_and_shows_collector(self):
        self.client.force_login(self.make_user("reception"))
        self.assertEqual(self.client.get(self.receipt_url).status_code, 404)
        paid_url = reverse("invoice_mark_paid", args=[self.invoice.pk])
        self.assertEqual(self.client.post(paid_url).status_code, 302)
        receipt = self.client.get(self.receipt_url)
        self.assertContains(receipt, "reception")
        self.assertContains(receipt, "130000")
        self.assertIn("no-store", receipt.headers["Cache-Control"])

    def test_patient_requires_verification_and_ownership_to_print(self):
        self.invoice.status = "Đã thanh toán"
        self.invoice.save(update_fields=["status"])
        self.client.force_login(self.patient_user)
        urls = (self.exam_url, self.prescription_url, self.receipt_url)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404)
        session = self.client.session
        session[f"patient_history_verified_{self.patient_user.pk}"] = self.patient.pk
        session.save()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200)

        other_user = self.make_user("patient", "other-patient")
        other_patient = Patient.objects.create(user=other_user, full_name="Bệnh nhân B")
        self.client.force_login(other_user)
        session = self.client.session
        session[f"patient_history_verified_{other_user.pk}"] = other_patient.pk
        session.save()
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    @override_settings(SEPAY_WEBHOOK_SECRET="")
    def test_claimed_visit_and_unpaid_invoice_are_visible_without_history_search(self):
        today = timezone.localdate()
        guest = Patient.objects.create(full_name="Bệnh nhân A", phone="0901234567")
        self.patient.phone = guest.phone
        self.patient.dob = today.replace(year=2000, month=1, day=1)
        self.patient.save(update_fields=["phone", "dob"])
        self.appointment.patient = guest
        self.appointment.appt_date = today
        self.appointment.save(update_fields=["patient", "appt_date"])
        self.invoice.payment_method = "qr"
        self.invoice.save(update_fields=["payment_method"])

        self.client.force_login(self.patient_user)
        home_url = reverse("patient_home")
        self.assertNotContains(self.client.get(home_url), "Thuốc A")
        self.client.post(reverse("patient_claim_booking"), {
            "booking_reference": str(self.appointment.public_reference),
            "phone": guest.phone,
        })
        page = self.client.get(home_url)
        self.assertContains(page, "Lượt khám hôm nay")
        self.assertContains(page, "Thuốc A")
        self.assertContains(page, "Chuyển khoản qua QR")
        self.assertContains(page, "Mã QR thanh toán của phòng khám")
        self.assertContains(page, '<span class="visit-complete">Đã khám</span>', html=True)
        self.assertFalse(page.context["history_verified"])
        self.assertEqual(self.client.get(self.prescription_url).status_code, 200)
        self.assertEqual(self.client.get(self.receipt_url).status_code, 404)

        self.invoice.payment_method = "cash"
        self.invoice.save(update_fields=["payment_method"])
        cash_page = self.client.get(home_url)
        self.assertContains(cash_page, "Tiền mặt tại quầy")
        self.assertNotContains(cash_page, "Mã QR thanh toán của phòng khám")
        self.invoice.payment_method = "qr"
        self.invoice.save(update_fields=["payment_method"])

        self.appointment.appt_date = today - timedelta(days=1)
        self.appointment.save(update_fields=["appt_date"])
        page = self.client.get(home_url)
        self.assertNotContains(page, "Thuốc A")
        self.assertContains(page, "Mã QR thanh toán của phòng khám")
        page = self.client.post(home_url, {
            "action": "search_history", "full_name": self.patient.full_name,
            "phone": guest.phone, "dob": "01/01/2000",
        })
        self.assertContains(page, "Thuốc A")
        self.assertContains(page, "Mã QR thanh toán của phòng khám")
        self.assertFalse(page.context["invoices"].exists())

        reception = self.make_user("reception")
        self.client.force_login(reception)
        self.client.post(reverse("invoice_mark_paid", args=[self.invoice.pk]))
        self.client.force_login(self.patient_user)
        page = self.client.post(home_url, {
            "action": "search_history", "full_name": self.patient.full_name,
            "phone": guest.phone, "dob": "01/01/2000",
        })
        self.assertNotContains(page, "Mã QR thanh toán của phòng khám")
        self.assertContains(page, self.receipt_url)

        self.appointment.appt_date = today
        self.appointment.save(update_fields=["appt_date"])
        page = self.client.get(home_url)
        self.assertContains(page, '<span class="visit-complete">Đã thanh toán</span>', html=True)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_today_visit_displays_reception_confirmation(self):
        self.appointment.appt_date = timezone.localdate()
        self.appointment.status = "Chờ xác nhận"
        self.appointment.save(update_fields=["appt_date", "status"])
        self.client.force_login(self.patient_user)
        home_url = reverse("patient_home")
        self.assertContains(self.client.get(home_url), "Chưa xác nhận")

        self.client.force_login(self.make_user("reception"))
        self.client.post(reverse("appointment_status_update", args=[self.appointment.pk]), {
            "status": "Đã xác nhận",
        })
        self.client.force_login(self.patient_user)
        self.assertContains(
            self.client.get(home_url), '<span class="visit-complete">Đã xác nhận</span>', html=True
        )
