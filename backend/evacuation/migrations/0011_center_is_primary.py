from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('evacuation', '0010_center_radius'),
    ]

    operations = [
        migrations.AddField(
            model_name='evacuationcenter',
            name='is_primary',
            field=models.BooleanField(default=True),
        ),
    ]
