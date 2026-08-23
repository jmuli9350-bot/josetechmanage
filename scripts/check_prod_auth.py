import os, sys
from dotenv import load_dotenv
# load .env.local if present
root = os.path.dirname(os.path.dirname(__file__))
env_local = os.path.join(root, '.env.local')
if os.path.exists(env_local):
    load_dotenv(env_local)
# ensure project on path
if root not in sys.path:
    sys.path.insert(0, root)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
import django
django.setup()
from django.contrib.auth import get_user_model, authenticate
User = get_user_model()
username = 'admin'
password = 'Admin@1234'
try:
    u = User.objects.filter(username=username).first()
    if not u:
        print('NO_USER')
    else:
        print('USER_FOUND', u.username, 'is_superuser=', u.is_superuser)
        ok = u.check_password(password)
        print('check_password:', ok)
        user = authenticate(username=username, password=password)
        print('authenticate returned:', user)
except Exception as e:
    import traceback
    traceback.print_exc()
