from django.core.management.base import BaseCommand
from school.models import School

class Command(BaseCommand):
    help = 'Create the default school'

    def handle(self, *args, **kwargs):
        school, created = School.objects.get_or_create(
            name='EduSMART',
            defaults={
                'email': 'info@josetech.com',
                'phone': '+254700000000',
                'address': 'Kenya'
            }
        )
        if created:
            self.stdout.write(self.style.SUCCESS(f'Successfully created school: {school.name}'))
        else:
            self.stdout.write(self.style.WARNING(f'School already exists: {school.name}'))