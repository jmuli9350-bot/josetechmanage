# Run inside `python manage.py shell < scripts/test_delete_user.py`
import sys
import shutil
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db import connection

User = get_user_model()

# Find a candidate user: not superuser and not site/school admin
candidate = User.objects.filter(is_superuser=False).exclude(role__in=['site_admin','school_admin']).first()
if not candidate:
    print('No suitable non-admin user found to delete. Aborting.')
    sys.exit(0)

print('Selected user: id=%s, username=%s, role=%s, is_active=%s' % (candidate.id, candidate.username, getattr(candidate,'role',None), candidate.is_active))

# Report counts of some related tables where user might appear
related_info = []
try:
    from payments.models import PaymentTransaction
    pt_count = PaymentTransaction.objects.filter(models.Q(created_by=candidate) | models.Q(user=candidate) | models.Q(student=candidate)).count()
    related_info.append(('payments.PaymentTransaction', pt_count))
except Exception as e:
    related_info.append(('payments.PaymentTransaction', 'model not available or error: %s' % (e,)))

try:
    from school.models import StudentMark
    sm_count = StudentMark.objects.filter(student=candidate).count()
    related_info.append(('school.StudentMark', sm_count))
except Exception as e:
    related_info.append(('school.StudentMark', 'model not available or error: %s' % (e,)))

print('Related object counts:')
for name, cnt in related_info:
    print(' - %s: %s' % (name, cnt))

print('\nAttempting delete in a transaction (database will be backed up separately).')

try:
    with transaction.atomic():
        cid = candidate.id
        candidate.delete()
        print('Delete completed successfully for user id=%s' % cid)
except Exception as e:
    import traceback
    print('Exception during delete:')
    traceback.print_exc()
    # Dump SQLite schema for inspection
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT name, sql FROM sqlite_master WHERE type='table';")
        rows = cursor.fetchall()
        print('\nSQLite tables and create SQL:')
        for r in rows:
            print('TABLE:', r[0])
            if r[1]:
                print(r[1][:500])
    except Exception:
        pass

print('\nDone.')
