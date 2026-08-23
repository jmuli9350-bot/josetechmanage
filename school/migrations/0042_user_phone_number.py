from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('school', '0041_schoolsettings_support_whatsapp'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='phone_number',
            field=models.CharField(blank=True, max_length=50),
        ),
    ]
