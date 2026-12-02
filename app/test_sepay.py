import hmac
import json
import time
from datetime import time as clock_time

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Appointment, AppointmentActivity, Invoice, Patient
from .views.payments import sepay_qr_url


@override_settings(SEPAY_WEBHOOK_SECRET="secret-test", SEPAY_BANK_ACCOUNT="001234", SEPAY_BANK_CODE="TPBank")
class SePayWebhookTests(TestCase):
    def setUp(self):
        self.appointment = Appointment.objects.create(
            patient=Patient.objects.create(full_name="Test Patient"),
            appt_date=timezone.localdate(), appt_time=clock_time(9),
        )
        self.invoice = Invoice.objects.create(appointment=self.appointment, amount=150000, payment_method="qr")
        self.payload = {
            "id": 123, "accountNumber": "001234", "transferType": "in",
            "code": self.invoice.payment_code, "transferAmount": 150000,
        }

    def send(self, changes=None, *, secret=b"secret-test", age=0):
        body = json.dumps({**self.payload, **(changes or {})}).encode()
        timestamp = str(int(time.time()) - age)
        signature = hmac.new(secret, timestamp.encode() + b"." + body, "sha256").hexdigest()
        return self.client.post(
            reverse("sepay_webhook"), body, content_type="application/json",
            HTTP_X_SEPAY_TIMESTAMP=timestamp, HTTP_X_SEPAY_SIGNATURE=f"sha256={signature}",
        )

    def test_signed_matching_transfer_confirms_once(self):
        self.assertIn(f"des={self.invoice.payment_code}", sepay_qr_url(self.invoice))
        self.assertEqual(self.send().json(), {"success": True})
        self.assertEqual(self.send().json(), {"success": True})
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, "Đã thanh toán")
        self.assertEqual(self.invoice.sepay_transaction_id, 123)
        self.assertIsNotNone(self.invoice.paid_at)
        self.assertEqual(AppointmentActivity.objects.filter(appointment=self.appointment).count(), 1)

    def test_invalid_signature_stale_timestamp_and_mismatches_never_confirm(self):
        self.assertEqual(self.send(secret=b"wrong").status_code, 401)
        self.assertEqual(self.send(age=301).status_code, 401)
        for changes in ({"transferAmount": 149999}, {"accountNumber": "0000"}, {"transferType": "out"}):
            self.assertEqual(self.send(changes).status_code, 200)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, "Chưa thanh toán")

    def test_dashboard_sample_is_acknowledged_without_marking_paid(self):
        response = self.send({"id": 0})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"success": True})
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, "Chưa thanh toán")
        self.assertIsNone(self.invoice.sepay_transaction_id)

    def test_transaction_cannot_pay_two_invoices(self):
        second = Invoice.objects.create(appointment=self.appointment, amount=150000, payment_method="qr")
        self.send({"code": None, "content": f"Thanh toan {self.invoice.payment_code}"})
        self.send({"code": second.payment_code})
        self.invoice.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(self.invoice.status, "Đã thanh toán")
        self.assertEqual(second.status, "Chưa thanh toán")
