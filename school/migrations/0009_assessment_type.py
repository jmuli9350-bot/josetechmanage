from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0008_assessment_studentmark_subject_alter_user_options_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='assessment',
            name='assessment_type',
            field=models.CharField(default='Class Assessment', max_length=100),
        ),
    ]
