import os
from dotenv import load_dotenv
import django
import sys

# Load Vercel pulled environment variables from .env.local if present
env_local = os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env.local')
if os.path.exists(env_local):
    load_dotenv(env_local)

project_root = os.path.dirname(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
django.setup()

from django.contrib.auth import get_user_model

User = get_user_model()
username = 'admin'
password = 'Admin@1234'
email = 'admin@example.com'

try:
    u = User.objects.get(username=username)
    u.set_password(password)
    u.is_superuser = True
    u.is_staff = True
    u.save()
    print('UPDATED')
except User.DoesNotExist:
    User.objects.create_superuser(username=username, email=email, password=password)
    print('CREATED')
