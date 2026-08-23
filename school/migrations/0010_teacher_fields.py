from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0009_assessment_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='teacher_subjects',
            field=models.CharField(blank=True, default='', help_text='Comma-separated list of subjects this teacher may record marks for.', max_length=255),
        ),
        migrations.AddField(
            model_name='user',
            name='is_class_teacher',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='user',
            name='class_teacher_of',
            field=models.CharField(blank=True, default='', max_length=100),
        ),
    ]
