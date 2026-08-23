import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
import django
django.setup()
from django.test import Client
c = Client()
r = c.get('/')
print('status', r.status_code)
print('cookies:', r.cookies)
b = r.content.decode('utf-8')
print('csrf present:', 'csrfmiddlewaretoken' in b)
idx = b.find('csrfmiddlewaretoken')
if idx != -1:
    print(b[idx-80:idx+120])
