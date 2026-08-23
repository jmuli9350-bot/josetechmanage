#!/usr/bin/env python
import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
django.setup()

from schools.models import User
from django.contrib.auth.hashers import check_password
from schools.backends import PasswordBackend

# Check if users exist
users = User.objects.all()
print(f"Total users in database: {users.count()}")
print("\nUser passwords (first 20 chars):")
for user in users[:5]:
    print(f"  {user.username}: {user.password[:20]}...")

# Test authentication
backend = PasswordBackend()

print("\n--- Testing Authentication ---")
demo_passwords = [
    ('admin123', 'site_admin'),
    ('school123', 'school_admin'),
    ('teacher01', 'teacher'),
    ('student01', 'student'),
    ('accounts01', 'accounts_clerk'),
]

for password, role in demo_passwords:
    test_user = backend.authenticate(None, password=password)
    if test_user:
        print(f"[OK] '{password}' -> {test_user.username} ({test_user.role})")
    else:
        print(f"[FAIL] '{password}' -> FAILED")

# Check password hashing
print("\n--- Checking Password Hash Format ---")
first_user = users.first()
if first_user:
    print(f"User: {first_user.username}")
    print(f"  Full password hash: {first_user.password}")
    
    # Try manual check
    test_pass = 'admin123'
    is_correct = check_password(test_pass, first_user.password)
    print(f"  Manual check_password('{test_pass}'): {is_correct}")
