from django.core.management.base import BaseCommand
from django.db.models import Q
from schools.models import User

class Command(BaseCommand):
    help = 'Check student user data for missing required admission fields.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--fix',
            action='store_true',
            help='Automatically assign placeholder values for missing student fields.',
        )

    def handle(self, *args, **options):
        students = User.objects.filter(role='student')
        missing_admission = students.filter(Q(admission_number__isnull=True) | Q(admission_number__exact=''))
        missing_class = students.filter(Q(class_name__isnull=True) | Q(class_name__exact=''))
        missing_birth = students.filter(Q(birth_certificate_number__isnull=True) | Q(birth_certificate_number__exact=''))

        self.stdout.write('Student data audit:')
        self.stdout.write(f'  Total student users: {students.count()}')
        self.stdout.write(f'  Missing admission number: {missing_admission.count()}')
        self.stdout.write(f'  Missing class name: {missing_class.count()}')
        self.stdout.write(f'  Missing birth certificate number: {missing_birth.count()}')

        if missing_admission.exists() or missing_class.exists() or missing_birth.exists():
            self.stdout.write('\nDetails for affected student accounts:')
            for student in students:
                issues = []
                if not student.admission_number:
                    issues.append('admission_number')
                if not student.class_name:
                    issues.append('class_name')
                if not student.birth_certificate_number:
                    issues.append('birth_certificate_number')
                if issues:
                    self.stdout.write(f'  - {student.get_full_name() or student.username} (id={student.id}) missing: {", ".join(issues)}')

        if options['fix']:
            self.stdout.write('\nAttempting to assign safe placeholder values...')
            for student in missing_admission:
                student.admission_number = f'AUTO-{student.id}-{student.username}'
                student.save(update_fields=['admission_number'])
                self.stdout.write(f'  Set admission number for {student.username} -> {student.admission_number}')
            for student in missing_class:
                student.class_name = 'Unknown Class'
                student.save(update_fields=['class_name'])
                self.stdout.write(f'  Set class_name for {student.username} -> Unknown Class')
            for student in missing_birth:
                if not student.birth_certificate_number:
                    student.birth_certificate_number = f'UNKNOWN-{student.id}'
                    student.save(update_fields=['birth_certificate_number'])
                    self.stdout.write(f'  Set birth_certificate_number for {student.username} -> {student.birth_certificate_number}')
            self.stdout.write('\nPlaceholder values assigned. Review and update the records with real information as soon as possible.')
        elif missing_admission.exists() or missing_class.exists() or missing_birth.exists():
            self.stdout.write('\nRun this command again with --fix to assign temporary placeholder values for missing student fields.')
        else:
            self.stdout.write('\nAll student records look complete.')
