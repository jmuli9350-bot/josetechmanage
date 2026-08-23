from django.db import migrations, models


def copy_package_prices(apps, schema_editor):
    Subscription = apps.get_model('school', 'Subscription')
    for subscription in Subscription.objects.select_related('package').all():
        subscription.price = subscription.package.price
        subscription.save(update_fields=['price'])


class Migration(migrations.Migration):
    dependencies = [
        ('school', '0051_pendingschoolregistration'),
    ]

    operations = [
        migrations.AddField(
            model_name='subscription',
            name='price',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.RunPython(copy_package_prices, migrations.RunPython.noop),
    ]