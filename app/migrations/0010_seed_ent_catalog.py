from django.db import migrations


SERVICES = (
    (
        "Tai",
        "Đo thính lực đơn âm",
        "Đánh giá ngưỡng nghe bằng đo thính lực; thực hiện theo chỉ định và quy trình của phòng khám.",
    ),
    (
        "Tai",
        "Đo nhĩ lượng",
        "Đánh giá chức năng tai giữa bằng thiết bị chuyên dụng.",
    ),
    (
        "Tai",
        "Làm sạch ống tai dưới nội soi",
        "Dịch vụ làm sạch ống tai do nhân viên y tế thực hiện sau khi đánh giá.",
    ),
    (
        "Mũi",
        "Nội soi mũi xoang",
        "Quan sát hốc mũi và vùng mũi xoang bằng thiết bị nội soi.",
    ),
    (
        "Mũi",
        "Đánh giá chức năng mũi",
        "Khám và đánh giá chức năng mũi theo quy trình chuyên môn của phòng khám.",
    ),
    (
        "Họng",
        "Nội soi vòm họng",
        "Quan sát vùng vòm họng bằng thiết bị nội soi.",
    ),
    (
        "Họng",
        "Đánh giá giọng nói và thanh quản",
        "Khám và đánh giá triệu chứng giọng nói, thanh quản theo chỉ định.",
    ),
)

MEDICINES = (
    ("Loratadine 10mg", "Kháng histamin", "viên"),
    ("Acetylcysteine 200mg", "Long đờm", "gói"),
    ("Ibuprofen 200mg", "Giảm đau, kháng viêm", "viên"),
    ("Mometasone furoate 50mcg/liều", "Thuốc xịt mũi", "chai"),
    ("Dung dịch Natri clorid 0.9% 500ml", "Rửa mũi", "chai"),
)


def seed_ent_catalog(apps, schema_editor):
    Department = apps.get_model("app", "Department")
    Service = apps.get_model("app", "Service")
    Medicine = apps.get_model("app", "Medicine")
    database = schema_editor.connection.alias

    departments = {
        name: Department.objects.using(database).get_or_create(name=name)[0]
        for name in ("Tai", "Mũi", "Họng")
    }

    for department_name, name, description in SERVICES:
        Service.objects.using(database).get_or_create(
            name=name,
            department=departments[department_name],
            defaults={"price": 0, "description": description},
        )

    for name, category, unit in MEDICINES:
        Medicine.objects.using(database).get_or_create(
            name=name,
            defaults={
                "category": category,
                "quantity": 0,
                "unit": unit,
                "price": 0,
                "manufacturer": "",
                "expiry_date": None,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0009_appointmentactivity_clinicnotification_doctortimeoff"),
    ]

    operations = [
        migrations.RunPython(seed_ent_catalog, migrations.RunPython.noop),
    ]
