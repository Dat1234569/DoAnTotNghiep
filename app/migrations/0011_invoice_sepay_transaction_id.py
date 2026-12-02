from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("app", "0010_seed_ent_catalog")]
    operations = [
        migrations.AddField(
            model_name="invoice", name="sepay_transaction_id",
            field=models.PositiveBigIntegerField(blank=True, editable=False, null=True, unique=True),
        ),
    ]
