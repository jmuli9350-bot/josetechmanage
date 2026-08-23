# Generated migration for unique constraint

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0036_attendancesession_session_type'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='attendancesession',
            unique_together={('school', 'teacher', 'class_name', 'date', 'session_type')},
        ),
    ]
