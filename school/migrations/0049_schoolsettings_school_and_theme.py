from django.db import migrations, models
import django.db.models.deletion


def create_school_settings(apps, schema_editor):
    School = apps.get_model('school', 'School')
    SchoolSettings = apps.get_model('school', 'SchoolSettings')
    fallback = SchoolSettings.objects.filter(school__isnull=True).first()
    for school in School.objects.all():
        if SchoolSettings.objects.filter(school=school).exists():
            continue
        values = {}
        if fallback:
            for field in SchoolSettings._meta.fields:
                if field.name not in {'id', 'school', 'updated_at'}:
                    values[field.name] = getattr(fallback, field.name)
        values['school_name'] = school.name
        SchoolSettings.objects.create(school=school, **values)


class Migration(migrations.Migration):
    dependencies = [
        ('school', '0048_merge_phone_number_sms_rate'),
    ]

    operations = [
        migrations.AddField(
            model_name='schoolsettings',
            name='school',
            field=models.OneToOneField(
                blank=True,
                help_text='School-owned settings. A blank school is reserved for platform fallback settings.',
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='settings',
                to='school.school',
            ),
        ),
        migrations.AddField(
            model_name='schoolsettings',
            name='theme',
            field=models.CharField(
                choices=[('heritage', 'Heritage Blue & Gold'), ('garden', 'Garden Green & Coral')],
                default='heritage',
                help_text='Visual theme selected by the school administrator.',
                max_length=20,
            ),
        ),
        migrations.RunPython(create_school_settings, migrations.RunPython.noop),
    ]