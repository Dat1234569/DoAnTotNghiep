from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def mark_insured_invoices_pending(apps, schema_editor):
    Invoice = apps.get_model("app", "Invoice")
    alias = schema_editor.connection.alias
    Invoice.objects.using(alias).filter(
        appointment__has_insurance=True
    ).update(insurance_status="pending")


class Migration(migrations.Migration):
    dependencies = [
        ("app", "0005_invoice_medicine_amounts"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="invoice",
            name="insurance_status",
            field=models.CharField(
                choices=[
                    ("not_applicable", "Không áp dụng"),
                    ("pending", "Chờ xác minh"),
                    ("verified", "Đã xác minh hợp lệ"),
                    ("invalid", "Không hợp lệ"),
                ],
                default="not_applicable",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="invoice",
            name="insurance_covered_amount",
            field=models.IntegerField(default=0, verbose_name="BHYT chi trả"),
        ),
        migrations.AddField(
            model_name="invoice",
            name="insurance_verified_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="verified_insurance_invoices",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="invoice",
            name="insurance_verified_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(mark_insured_invoices_pending, migrations.RunPython.noop),
    ]
