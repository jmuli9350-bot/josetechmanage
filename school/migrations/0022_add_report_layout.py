from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0021_package_school_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='schoolsettings',
            name='report_layout_style',
            field=models.CharField(choices=[('standard', 'Standard'), ('compact', 'Compact'), ('modern', 'Modern')], default='modern', help_text='Layout style for student academic reports', max_length=20),
        ),
    ]
