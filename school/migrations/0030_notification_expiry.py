from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0029_alter_user_admission_number_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='schoolsettings',
            name='notification_expiry_days',
            field=models.IntegerField(default=30, help_text='Days before notifications expire and disappear from dashboards. Set 0 for never expire.'),
        ),
    ]
