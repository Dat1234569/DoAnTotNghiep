from django.db import migrations, models


def preserve_existing_invoice_amounts(apps, schema_editor):
    Invoice = apps.get_model("app", "Invoice")
    Invoice.objects.using(schema_editor.connection.alias).update(
        service_amount=models.F("amount")
    )


class Migration(migrations.Migration):
    dependencies = [
        ("app", "0004_public_booking_health_insurance"),
    ]

    operations = [
        migrations.AddField(
            model_name="invoice",
            name="service_amount",
            field=models.IntegerField(default=0, verbose_name="Chi phí khám/dịch vụ"),
        ),
        migrations.AddField(
            model_name="invoice",
            name="medicine_amount",
            field=models.IntegerField(default=0, verbose_name="Tiền thuốc"),
        ),
        migrations.RunPython(preserve_existing_invoice_amounts, migrations.RunPython.noop),
    ]
