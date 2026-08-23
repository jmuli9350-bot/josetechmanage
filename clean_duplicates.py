import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
django.setup()

from school.models import AttendanceSession

# Find and remove duplicate sessions (keep the most recent one)
seen = set()
for session in AttendanceSession.objects.all().order_by('created_at'):
    key = (session.school_id, session.teacher_id, session.class_name, str(session.date))
    if key in seen:
        print(f"Deleting duplicate session: {session}")
        session.delete()
    else:
        seen.add(key)
        print(f"Keeping session: {session}")

print("Duplicate cleanup complete!")
