from django.core.management.base import BaseCommand
from django.utils.text import slugify

from school.models import School, User


class Command(BaseCommand):
    help = 'Assign users missing a school to schools using heuristics (slug/email/username)'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply changes instead of dry-run')

    def handle(self, *args, **options):
        apply = options.get('apply', False)
        schools = list(School.objects.all())
        if not schools:
            self.stdout.write('No schools found. Exiting.')
            return

        orphan_users = User.objects.filter(school__isnull=True).exclude(is_superuser=True).exclude(role='site_admin')
        if not orphan_users.exists():
            self.stdout.write('No users without a school found.')
            return

        assignments = []
        for user in orphan_users:
            uname = (user.username or '').strip().lower()
            email = (user.email or '').lower()
            matched_school = None

            for s in schools:
                slugs = set([
                    slugify(s.name).lower() if s.name else '',
                    (s.name or '').lower().replace(' ', '-'),
                    (s.name or '').lower().replace(' ', '_'),
                ])
                # Match username exactly or startswith slug + separator
                if uname in slugs or any(uname.startswith(f"{ss}_") or uname.startswith(f"{ss}-") for ss in slugs):
                    matched_school = s
                    break
                # Match email contains school slug
                if email and any(ss and ss in email for ss in slugs):
                    matched_school = s
                    break

            if matched_school:
                assignments.append((user, matched_school))

        if not assignments:
            self.stdout.write('No heuristic matches found for orphan users.')
            return

        self.stdout.write(f'Found {len(assignments)} potential assignments:')
        for u, s in assignments:
            self.stdout.write(f'  User {u.id} "{u.username}" -> School {s.id} "{s.name}"')

        if apply:
            for u, s in assignments:
                u.school = s
                u.save(update_fields=['school'])
            self.stdout.write(self.style.SUCCESS(f'Applied {len(assignments)} assignments.'))
        else:
            self.stdout.write('Dry-run mode. Re-run with --apply to perform assignments.')
