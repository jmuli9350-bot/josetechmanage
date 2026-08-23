from django.core.management.base import BaseCommand
from schools.models import User

class Command(BaseCommand):
    help = 'Populate initial users'

    def handle(self, *args, **options):
        if User.objects.exists():
            self.stdout.write('Users already exist.')
            return

        users = [
            {'username': 'site_admin', 'first_name': 'Alex', 'last_name': 'Chen', 'role': 'site_admin', 'password': 'admin123', 'email': 'admin@josetechmanage.com'},
            {'username': 'school_admin', 'first_name': 'Maria', 'last_name': 'Gonzales', 'role': 'school_admin', 'password': 'school123', 'email': 'schooladmin@josetechmanage.com'},
            {'username': 'teacher_john', 'first_name': 'John', 'last_name': 'Matthews', 'role': 'teacher', 'password': 'teacher01', 'department': 'Mathematics'},
            {'username': 'student_emma', 'first_name': 'Emma', 'last_name': 'Watson', 'role': 'student', 'password': 'student01', 'class_name': 'Grade 10A'},
            {'username': 'hod_acad', 'first_name': 'Linda', 'last_name': 'Park', 'role': 'hod_academics', 'password': 'hod_acad', 'department': 'Academics'},
            {'username': 'accounts_clerk', 'first_name': 'Robert', 'last_name': 'King', 'role': 'accounts_clerk', 'password': 'accounts01', 'department': 'Finance'},
            {'username': 'hod_sports', 'first_name': 'Mike', 'last_name': 'Johnson', 'role': 'hod_sports', 'password': 'hod_sports', 'department': 'Games & Sports'},
        ]

        for user_data in users:
            user = User.objects.create_user(**user_data)
            self.stdout.write(f'Created user: {user.username}')

        self.stdout.write('Initial users populated.')