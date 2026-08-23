from django.core.management.base import BaseCommand
from django.utils import timezone
from django.contrib.auth.models import User
from django.db.models import Q
from school.models import School, Subscription, Notification
from datetime import timedelta


class Command(BaseCommand):
    help = 'Check for expiring subscriptions and send notifications to school admins'

    def handle(self, *args, **options):
        self.stdout.write('Checking subscription expiry...')

        now = timezone.now()
        warning_days = [7, 3, 1]  # Send warnings at 7, 3, and 1 days before expiry

        for days in warning_days:
            expiry_date = now + timedelta(days=days)
            
            # Find subscriptions that will expire on the target date
            expiring_subscriptions = Subscription.objects.filter(
                active=True,
                end_date__date=expiry_date.date()
            ).select_related('school', 'package')

            for subscription in expiring_subscriptions:
                school = subscription.school
                package = subscription.package

                # Get all school admins for this school
                school_admins = User.objects.filter(
                    school=school,
                    role='school_admin',
                    is_active=True
                )

                if not school_admins.exists():
                    self.stdout.write(
                        self.style.WARNING(
                            f'No active school admins found for {school.name}, skipping notification'
                        )
                    )
                    continue

                # Create notification for each school admin
                for admin in school_admins:
                    # Check if we already sent a notification for this expiry period
                    recent_notification = Notification.objects.filter(
                        recipients=admin,
                        message__icontains=f'subscription',
                        created_at__gte=now - timedelta(days=1)
                    ).filter(
                        message__icontains=f'expires in {days} days'
                    ).exists()

                    if recent_notification:
                        self.stdout.write(
                            self.style.NOTICE(
                                f'Notification already sent to {admin.username} for {school.name} ({days} days warning)'
                            )
                        )
                        continue

                    # Create the notification
                    message = (
                        f'Your school subscription for {package.name} will expire in {days} days. '
                        f'Please contact the site administrator to renew your subscription to avoid service interruption. '
                        f'Current subscription ends on {subscription.end_date.strftime("%B %d, %Y")}.'
                    )

                    notification = Notification.objects.create(
                        message=message,
                        created_by=None  # System notification
                    )
                    notification.recipients.add(admin)

                    self.stdout.write(
                        self.style.SUCCESS(
                            f'Sent subscription expiry notification to {admin.username} for {school.name} ({days} days warning)'
                        )
                    )

        # Check for expired subscriptions (already expired)
        expired_subscriptions = Subscription.objects.filter(
            active=True,
            end_date__lt=now
        ).select_related('school', 'package')

        for subscription in expired_subscriptions:
            school = subscription.school
            package = subscription.package

            # Get all school admins for this school
            school_admins = User.objects.filter(
                school=school,
                role='school_admin',
                is_active=True
            )

            if not school_admins.exists():
                continue

            for admin in school_admins:
                # Check if we already sent an expired notification today
                recent_notification = Notification.objects.filter(
                    recipients=admin,
                    message__icontains='subscription has expired',
                    created_at__gte=now - timedelta(days=1)
                ).exists()

                if recent_notification:
                    continue

                # Create the notification
                message = (
                    f'Your school subscription for {package.name} has expired on {subscription.end_date.strftime("%B %d, %Y")}. '
                    f'Please contact the site administrator immediately to renew your subscription and restore full access to the platform.'
                )

                notification = Notification.objects.create(
                    message=message,
                    created_by=None  # System notification
                )
                notification.recipients.add(admin)

                self.stdout.write(
                    self.style.WARNING(
                        f'Sent subscription expired notification to {admin.username} for {school.name}'
                    )
                )

        self.stdout.write(self.style.SUCCESS('Subscription expiry check completed successfully'))
