from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('school', '0049_schoolsettings_school_and_theme'),
    ]

    operations = [
        migrations.AddField(
            model_name='schoolsettings',
            name='accent_color',
            field=models.CharField(default='#D6A928', max_length=7),
        ),
        migrations.AddField(
            model_name='schoolsettings',
            name='primary_color',
            field=models.CharField(default='#244A86', max_length=7),
        ),
    ]