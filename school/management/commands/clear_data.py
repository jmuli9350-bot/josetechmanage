from django.core.management.base import BaseCommand
from django.db import connection
from schools.models import User, StudentBalance, Invoice, Payment, Expense, InvoiceSent, Notification
from django.contrib.auth.models import Group


class Command(BaseCommand):
    help = 'Clear all data except admin users. Useful for starting fresh with a clean database.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Confirm the data deletion without prompting',
        )

    def handle(self, *args, **options):
        if not options['confirm']:
            self.stdout.write(self.style.WARNING(
                '\n⚠️  WARNING: This will delete ALL users except admins, plus all related data:'
                '\n   - All Students, Teachers, HOD, Accounts Clerks'
                '\n   - All Invoices, Payments, Expenses'
                '\n   - All Student Balances'
                '\n   - All Notifications'
                '\n\n✅ ADMIN USERS WILL BE PRESERVED'
                '\n\nType "yes" to continue, or anything else to cancel: '
            ))
            confirm = input().strip().lower()
            if confirm != 'yes':
                self.stdout.write(self.style.ERROR('❌ Operation cancelled.'))
                return

        try:
            self.stdout.write('Starting data cleanup...\n')

            # Count before deletion
            total_users_before = User.objects.count()
            admin_count = User.objects.filter(role__in=['site_admin', 'school_admin']).count()

            # Delete non-admin users (this will cascade delete related data)
            non_admin_users = User.objects.exclude(role__in=['site_admin', 'school_admin'])
            non_admin_count = non_admin_users.count()
            
            self.stdout.write(f'Deleting {non_admin_count} non-admin users...')
            non_admin_users.delete()

            # Delete related data that might not cascade properly
            self.stdout.write('Cleaning up related data...')
            
            Invoice.objects.all().delete()
            self.stdout.write('  ✓ Cleared Invoices')
            
            Payment.objects.all().delete()
            self.stdout.write('  ✓ Cleared Payments')
            
            Expense.objects.all().delete()
            self.stdout.write('  ✓ Cleared Expenses')
            
            StudentBalance.objects.all().delete()
            self.stdout.write('  ✓ Cleared Student Balances')
            
            InvoiceSent.objects.all().delete()
            self.stdout.write('  ✓ Cleared Invoice Sent Records')
            
            Notification.objects.all().delete()
            self.stdout.write('  ✓ Cleared Notifications')

            # Verify final state
            final_user_count = User.objects.count()
            final_admin_count = User.objects.filter(role__in=['site_admin', 'school_admin']).count()

            self.stdout.write(self.style.SUCCESS('\n✅ Data cleanup completed successfully!\n'))
            self.stdout.write(f'   Users before: {total_users_before}')
            self.stdout.write(f'   Admins deleted: 0')
            self.stdout.write(f'   Other users deleted: {non_admin_count}')
            self.stdout.write(f'   Users remaining: {final_user_count}')
            self.stdout.write(f'   Admin accounts preserved: {final_admin_count}')
            self.stdout.write(self.style.SUCCESS(
                '\n🎉 Database is now clean! Ready for new user registrations.\n'
            ))

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'\n❌ Error during cleanup: {str(e)}'))
            raise
