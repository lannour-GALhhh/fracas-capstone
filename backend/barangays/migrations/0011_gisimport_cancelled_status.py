from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('barangays', '0010_gisimport_streets_kind'),
    ]

    operations = [
        migrations.AlterField(
            model_name='gisimport',
            name='status',
            field=models.CharField(choices=[('pending', 'Pending'), ('running', 'Running'), ('succeeded', 'Succeeded'), ('failed', 'Failed'), ('cancelled', 'Cancelled')], default='pending', max_length=10),
        ),
    ]
