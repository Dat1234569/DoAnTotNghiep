import uuid

from django.db import migrations, models


def prepare_public_references(apps, schema_editor):
    connection = schema_editor.connection
    table_name = "app_appointment"
    column_name = "public_reference"
    quote = schema_editor.quote_name

    with connection.cursor() as cursor:
        columns = {
            column.name
            for column in connection.introspection.get_table_description(cursor, table_name)
        }
        if column_name not in columns:
            column_type = models.UUIDField().db_type(connection)
            schema_editor.execute(
                f"ALTER TABLE {quote(table_name)} "
                f"ADD COLUMN {quote(column_name)} {column_type} NULL"
            )

        cursor.execute(
            f"SELECT {quote('id')}, {quote(column_name)} FROM {quote(table_name)}"
        )
        references = cursor.fetchall()

        seen = set()
        for appointment_id, reference in references:
            normalized_reference = str(reference).lower() if reference else None
            if normalized_reference is None or normalized_reference in seen:
                normalized_reference = uuid.uuid4().hex
                cursor.execute(
                    f"UPDATE {quote(table_name)} SET {quote(column_name)} = %s "
                    f"WHERE {quote('id')} = %s",
                    [normalized_reference, appointment_id],
                )
            seen.add(normalized_reference)

class Migration(migrations.Migration):

    dependencies = [
        ("app", "0003_invoice_paid_at"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    prepare_public_references,
                    migrations.RunPython.noop,
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="appointment",
                    name="public_reference",
                    field=models.UUIDField(
                        blank=True,
                        editable=False,
                        null=True,
                    ),
                ),
            ],
        ),
        migrations.AlterField(
            model_name="appointment",
            name="public_reference",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.AddField(
            model_name="appointment",
            name="allergies_at_booking",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="appointment",
            name="medical_history_at_booking",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="appointment",
            name="current_medications",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="appointment",
            name="has_insurance",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="appointment",
            name="insurance_number",
            field=models.CharField(blank=True, max_length=50),
        ),
    ]
