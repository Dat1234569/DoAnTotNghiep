import hmac
import json
import re
import time
from urllib.parse import urlencode

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..models import Invoice
from .notifications import _notify_appointment_patient, _record_appointment_activity


def sepay_enabled():
    return bool(settings.SEPAY_WEBHOOK_SECRET and settings.SEPAY_BANK_ACCOUNT and settings.SEPAY_BANK_CODE)


def sepay_qr_url(invoice):
    if not sepay_enabled() or invoice.payment_method != "qr" or invoice.amount <= 0:
        return ""
    query = urlencode({
        "acc": settings.SEPAY_BANK_ACCOUNT, "bank": settings.SEPAY_BANK_CODE,
        "amount": invoice.amount, "des": invoice.payment_code,
    })
    return f"https://vietqr.app/img?{query}"


def confirm_invoice_payment(invoice, actor=None, *, sepay_transaction_id=None):
    invoice.status = "Đã thanh toán"
    invoice.paid_at = timezone.now()
    invoice.sepay_transaction_id = sepay_transaction_id
    invoice.save(update_fields=["status", "paid_at", "sepay_transaction_id"])
    _record_appointment_activity(
        actor, invoice.appointment, "Xác nhận thanh toán",
        f"Hóa đơn #{invoice.pk} đã được thanh toán.",
    )
    _notify_appointment_patient(
        invoice.appointment, "Thanh toán đã được xác nhận",
        f"Hóa đơn ngày {invoice.appointment.appt_date:%d/%m/%Y} đã được ghi nhận thanh toán.",
    )


@csrf_exempt
@require_POST
def sepay_webhook(request):
    if not sepay_enabled():
        return JsonResponse({"success": False}, status=503)
    timestamp = request.headers.get("X-SePay-Timestamp", "")
    signature = request.headers.get("X-SePay-Signature", "")
    if (
        not re.fullmatch(r"[0-9]{1,12}", timestamp)
        or abs(time.time() - int(timestamp)) > 300
        or not re.fullmatch(r"sha256=[0-9a-f]{64}", signature)
    ):
        return JsonResponse({"success": False}, status=401)
    body = request.body
    if len(body) > 16384:
        return JsonResponse({"success": False}, status=413)
    digest = hmac.new(settings.SEPAY_WEBHOOK_SECRET.encode(), timestamp.encode() + b"." + body, "sha256")
    if not hmac.compare_digest(signature, f"sha256={digest.hexdigest()}"):
        return JsonResponse({"success": False}, status=401)
    try:
        data = json.loads(body)
    except (UnicodeError, ValueError):
        return JsonResponse({"success": False}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"success": False}, status=400)
    transaction_id = data.get("id")
    if type(transaction_id) is int and transaction_id == 0:
        # SePay's dashboard test delivery carries a mock ID and must not settle an invoice.
        return JsonResponse({"success": True})
    amount = data.get("transferAmount")
    if type(transaction_id) is not int or not 0 < transaction_id <= 2**63 - 1 or type(amount) is not int or amount <= 0:
        return JsonResponse({"success": False}, status=400)
    if data.get("transferType") != "in" or data.get("accountNumber") != settings.SEPAY_BANK_ACCOUNT:
        return JsonResponse({"success": True})

    code = data.get("code")
    if not code and isinstance(data.get("content"), str):
        matches = set(re.findall(r"(?<![A-Z0-9])DH[0-9]{8,19}(?![A-Z0-9])", data["content"].upper()))
        if len(matches) == 1:
            code = matches.pop()
    if not isinstance(code, str) or not re.fullmatch(r"DH[0-9]{8,19}", code):
        return JsonResponse({"success": True})

    try:
        with transaction.atomic():
            invoice = Invoice.objects.select_for_update().filter(pk=int(code[2:]), payment_method="qr").first()
            if (
                invoice and invoice.payment_code == code
                and invoice.status == "Chưa thanh toán" and invoice.amount == amount
                and not Invoice.objects.filter(sepay_transaction_id=transaction_id).exists()
            ):
                confirm_invoice_payment(invoice, sepay_transaction_id=transaction_id)
    except IntegrityError:
        if not Invoice.objects.filter(sepay_transaction_id=transaction_id).exists():
            raise
    return JsonResponse({"success": True})
