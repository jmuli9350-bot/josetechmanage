from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model
from django.db import transaction
import secrets


class Command(BaseCommand):
    help = 'Promote all users with role "accounts_clerk" to school_admin and optionally set new passwords.'

    def add_arguments(self, parser):
        parser.add_argument('--set-passwords', action='store_true', dest='set_passwords', help='Generate and set new passwords for promoted users')
        parser.add_argument('--dry-run', action='store_true', dest='dry_run', help='Do not save changes, only show what would be done')
        parser.add_argument('--length', type=int, dest='length', default=14, help='Length of generated passwords')

    def handle(self, *args, **options):
        User = get_user_model()
        set_passwords = options.get('set_passwords')
        dry_run = options.get('dry_run')
        length = options.get('length') or 14

        clerks = User.objects.filter(role='accounts_clerk')
        if not clerks.exists():
            self.stdout.write(self.style.WARNING('No users found with role "accounts_clerk"'))
            return

        self.stdout.write(f'Found {clerks.count()} accounts_clerk user(s).')

        results = []

        for u in clerks:
            new_password = None
            if set_passwords:
                # generate url-safe password then trim to length
                new_password = secrets.token_urlsafe(length)[:length]

            results.append({'username': u.username, 'email': u.email or '', 'school': getattr(u.school, 'name', None), 'new_password': new_password})

        # Show summary
        for r in results:
            self.stdout.write(f"- {r['username']} ({r['email']}) - school: {r['school']} - new_password: {r['new_password']}")

        if dry_run:
            self.stdout.write(self.style.NOTICE('Dry run complete — no changes saved.'))
            return

        confirm = input('Proceed to apply changes to these users? Type YES to continue: ')
        if confirm.strip() != 'YES':
            self.stdout.write(self.style.ERROR('Aborted by user. No changes made.'))
            return

        with transaction.atomic():
            for r in results:
                u = User.objects.filter(username=r['username']).first()
                if not u:
                    continue
                u.role = 'school_admin'
                u.is_staff = True
                u.is_superuser = False
                if r['new_password']:
                    u.set_password(r['new_password'])
                u.save()

        self.stdout.write(self.style.SUCCESS('Promoted accounts_clerk users to school_admin successfully.'))
        self.stdout.write('Note: passwords were printed above for your records if the --set-passwords flag was used.')
