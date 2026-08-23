from django.core.management.base import BaseCommand
from django.utils.text import slugify
from django.db import transaction

from school.models import School, User


class Command(BaseCommand):
    help = 'Create mock data: 3 schools each with 3 students and 3 teachers.'

    def add_arguments(self, parser):
        parser.add_argument('--commit', action='store_true', help='Apply changes to the database. Without this flag the command runs in dry-run mode.')

    def handle(self, *args, **options):
        commit = options.get('commit', False)
        schools = []
        for i in range(1, 4):
            name = f"Mock School {i}"
            # Use existing school if present to avoid duplicates
            school, created = School.objects.get_or_create(name=name, defaults={'is_active': True}) if commit else (School(name=name, is_active=True), True)
            schools.append((school, created))

        self.stdout.write(f'Prepared {len(schools)} schools to create or ensure exist.')
        if not commit:
            for s, created in schools:
                status = 'will be created' if created else 'already exists'
                self.stdout.write(f'  - {s.name}: {status}')
            self.stdout.write('Dry run complete. Use --commit to create records in the database.')
            return

        with transaction.atomic():
            for s, created in schools:
                if created:
                    s.save()
                    self.stdout.write(self.style.SUCCESS(f'Created school: {s.name}'))
                else:
                    self.stdout.write(self.style.WARNING(f'Using existing school: {s.name}'))

                slug = slugify(s.name) or s.name.lower().replace(' ', '_')

                # Ensure a school admin exists
                admin_qs = User.objects.filter(role='school_admin', school=s)
                if not admin_qs.exists():
                    base_admin_username = f"{slug}-admin"
                    admin_username = base_admin_username
                    counter = 1
                    while User.objects.filter(username=admin_username).exists():
                        admin_username = f"{base_admin_username}{counter}"
                        counter += 1
                    admin_password = 'adminpass123'
                    admin_user = User.objects.create_user(username=admin_username, password=admin_password, role='school_admin', is_active=True)
                    admin_user.school = s
                    admin_user.save()
                    self.stdout.write(self.style.SUCCESS(f'Created admin: {admin_username} (school={s.name})'))
                else:
                    self.stdout.write(self.style.WARNING(f'Admin already exists for {s.name}'))

                # Create teachers if missing
                for t in range(1, 4):
                    username = f"{slug}-teacher{t}"
                    if not User.objects.filter(username=username).exists():
                        password = 'password123'
                        user = User.objects.create_user(username=username, password=password, role='teacher', is_active=True)
                        user.school = s
                        user.save()
                        self.stdout.write(self.style.SUCCESS(f'Created teacher: {username} (school={s.name})'))
                    else:
                        self.stdout.write(self.style.WARNING(f'Teacher already exists: {username}'))

                # Create students (students require admission_number and class_name)
                for st in range(1, 4):
                    username = f"{slug}-student{st}"
                    admission_number = f"{slug.upper()}-ADM{st}"
                    if not User.objects.filter(username=username).exists():
                        password = 'password123'
                        user = User.objects.create_user(
                            username=username,
                            password=password,
                            role='student',
                            is_active=True,
                            admission_number=admission_number,
                            class_name='Grade 1',
                            birth_certificate_number=f'BC-{slug}-{st}'
                        )
                        user.school = s
                        user.save()
                        self.stdout.write(self.style.SUCCESS(f'Created student: {username} (admission={admission_number})'))
                    else:
                        self.stdout.write(self.style.WARNING(f'Student already exists: {username}'))

        self.stdout.write(self.style.SUCCESS('Mock data creation complete.'))
