#!/usr/bin/env python
import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
django.setup()

from django.contrib.auth import get_user_model
from school.models import Package, ActivationCode, School

User = get_user_model()

# Create a superuser if it doesn't exist
if not User.objects.filter(username='superadmin').exists():
    User.objects.create_superuser('superadmin', 'admin@example.com', 'admin123')
    print("✓ Created superadmin user")
else:
    print("✓ Superadmin user already exists")

# Create a test package if it doesn't exist
pkg, created = Package.objects.get_or_create(
    name='Test Package',
    defaults={'price': 0, 'duration_days': 30}
)
if created:
    print(f"✓ Created package: {pkg.name}")
else:
    print(f"✓ Package exists: {pkg.name}")

# Create 3 activation codes
codes = []
for i in range(3):
    code = ActivationCode.objects.create(package=pkg, issued_by=User.objects.get(username='superadmin'))
    codes.append(code.code)
    print(f"✓ Created activation code {i+1}: {code.code}")

print("\n✓ Setup complete!")
print("\nGenerated activation codes:")
for i, code in enumerate(codes, 1):
    print(f"  {i}. {code}")
