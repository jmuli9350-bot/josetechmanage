from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('school', '0050_schoolsettings_theme_colors'),
    ]

    operations = [
        migrations.CreateModel(
            name='PendingSchoolRegistration',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('admin_full_name', models.CharField(max_length=255)),
                ('admin_role', models.CharField(blank=True, max_length=100)),
                ('username', models.CharField(max_length=150)),
                ('admin_email', models.EmailField(max_length=254)),
                ('admin_phone', models.CharField(max_length=50)),
                ('password_hash', models.CharField(max_length=128)),
                ('school_name', models.CharField(max_length=255)),
                ('school_type', models.CharField(blank=True, max_length=100)),
                ('school_location', models.CharField(max_length=255)),
                ('school_address', models.TextField()),
                ('payment_phone', models.CharField(blank=True, max_length=50)),
                ('status', models.CharField(choices=[('pending', 'Pending activation code'), ('activated', 'Activated'), ('rejected', 'Rejected')], default='pending', max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('activated_at', models.DateTimeField(blank=True, null=True)),
                ('activation_code', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='pending_registration', to='school.activationcode')),
                ('package', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='pending_registrations', to='school.package')),
            ],
            options={
                'ordering': ('-created_at',),
            },
        ),
    ]
