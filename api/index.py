import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')

from school_management.wsgi import application

app = application
