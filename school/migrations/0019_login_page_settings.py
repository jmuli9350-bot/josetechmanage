from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0018_payment_receipts_control'),
    ]

    operations = [
        migrations.AddField(
            model_name='schoolsettings',
            name='login_page_headline',
            field=models.CharField(blank=True, default='Hi, Welcome Back', help_text='Headline shown on the login page', max_length=255),
        ),
        migrations.AddField(
            model_name='schoolsettings',
            name='login_page_subtitle',
            field=models.CharField(blank=True, default='Enter your username and password.', help_text='Subtitle shown on the login page', max_length=255),
        ),
        migrations.AddField(
            model_name='schoolsettings',
            name='login_display_order',
            field=models.CharField(choices=[('name_first', 'School Name First'), ('logo_first', 'Logo First')], default='name_first', help_text='Order in which school name and logo appear on the login page', max_length=20),
        ),
    ]
