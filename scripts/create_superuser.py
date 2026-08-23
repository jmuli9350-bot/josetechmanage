from django.contrib.auth import get_user_model

User = get_user_model()
username = 'admin'
password = 'Admin@1234'
email = 'admin@example.com'

try:
    u = User.objects.get(username=username)
    u.set_password(password)
    # make sure flags are set
    try:
        u.is_superuser = True
        u.is_staff = True
    except Exception:
        pass
    u.save()
    print('Updated existing superuser')
except User.DoesNotExist:
    User.objects.create_superuser(username=username, email=email, password=password)
    print('Created new superuser')
