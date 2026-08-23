from django.contrib.auth.backends import ModelBackend
from django.db.models import Q
from .models import User

DEMO_PASSWORD_MAP = {
    'admin123': 'site_admin',
    'school123': 'school_admin',
}

class PasswordBackend(ModelBackend):
    """
    Custom authentication backend that allows login via username, email, or admission number plus password.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or password is None:
            return None

        username = username.strip()

        # Allow login via username, email, or admission number in one query
        user = User.objects.filter(
            Q(username__iexact=username)
            | Q(email__iexact=username)
            | Q(admission_number__iexact=username)
        ).first()

        if user and user.check_password(password):
            return user
        return None

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None