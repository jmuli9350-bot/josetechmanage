from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0027_add_pos_categories'),
    ]

    operations = [
        migrations.AddField(
            model_name='supplier',
            name='school',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='suppliers', to='school.school'),
        ),
    ]
