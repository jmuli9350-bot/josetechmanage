from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from school.models import User, School as AppSchool

try:
    from site_admin.models import School as SiteAdminSchool
except Exception:
    SiteAdminSchool = None


class Command(BaseCommand):
    help = 'Populate User.school for legacy users using site_admin.School.school_admin mapping.'

    def add_arguments(self, parser):
        parser.add_argument('--commit', action='store_true', help='Apply changes to the database. Without this flag the command runs in dry-run mode.')

    def handle(self, *args, **options):
        commit = options.get('commit', False)
        if SiteAdminSchool is None:
            self.stdout.write(self.style.ERROR('site_admin.School model not available; nothing to do.'))
            return

        mappings = []
        for sas in SiteAdminSchool.objects.all():
            admin_user = getattr(sas, 'school_admin', None)
            if not admin_user:
                continue
            # Try to find a matching AppSchool by name
            app_school = AppSchool.objects.filter(name__iexact=sas.name).first()
            if not app_school:
                # create a minimal AppSchool record so the user can be linked
                app_school = AppSchool(name=sas.name, is_active=sas.is_active if hasattr(sas, 'is_active') else True)
                if commit:
                    app_school.save()
            mappings.append((admin_user, app_school))

        if not mappings:
            self.stdout.write('No legacy site_admin -> school mappings found.')
            return

        self.stdout.write(f'Found {len(mappings)} mappings to apply.')
        for user, app_school in mappings:
            self.stdout.write(f'User: {user.username} -> School: {app_school.name} (id={getattr(app_school, "id", None)})')

        if not commit:
            self.stdout.write(self.style.WARNING('Dry run complete. Use --commit to apply changes.'))
            return

        # Apply changes in a transaction
        with transaction.atomic():
            for user, app_school in mappings:
                if user.school_id != getattr(app_school, 'id', None):
                    user.school = app_school
                    user.save(update_fields=['school'])
                    self.stdout.write(self.style.SUCCESS(f'Linked user {user.username} -> school {app_school.name}'))

        self.stdout.write(self.style.SUCCESS('Population complete.'))
