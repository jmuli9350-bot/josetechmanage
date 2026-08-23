#!/usr/bin/env python
import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
django.setup()

from django.contrib.auth import get_user_model
from school.models import (
    School, User, Payment, Invoice, StudentBalance, PaymentCategory
)
from decimal import Decimal
from django.utils import timezone

User = get_user_model()

print("=" * 80)
print("SETUP: Creating Clerks and Recording Payments in Each School")
print("=" * 80)

# Get all 3 Test Academy schools
schools = School.objects.filter(name__iexact='Test Academy').order_by('id')
print(f"\nFound {schools.count()} schools\n")

# Create payment category
category, _ = PaymentCategory.objects.get_or_create(
    name='Tuition Fee',
    defaults={'description': 'Monthly tuition payment'}
)

# Setup for each school
clerks_data = {}

for school_num, school in enumerate(schools, 1):
    print(f"--- School {school_num} (ID: {school.id}) ---")
    
    # Get school admin
    admin_user = User.objects.filter(school=school, role='school_admin').first()
    print(f"Admin: {admin_user.username if admin_user else 'NOT FOUND'}")
    
    # Create a student in this school
    student_username = f"student_s{school.id}"
    student, created = User.objects.get_or_create(
        username=student_username,
        defaults={
            'password': 'student123',
            'role': 'student',
            'school': school,
            'admission_number': f'ADM-S{school.id}-001',
            'class_name': 'Form 1',
            'birth_certificate_number': f'BC-S{school.id}-001',
            'is_active': True,
        }
    )
    if created:
        student.set_password('student123')
        student.save()
        print(f"✓ Created student: {student_username}")
    else:
        print(f"✓ Student exists: {student_username}")
    
    # Create a clerk in this school
    clerk_username = f"clerk_s{school.id}"
    clerk, created = User.objects.get_or_create(
        username=clerk_username,
        defaults={
            'password': f'clerk_pass_s{school.id}',
            'role': 'accounts_clerk',
            'school': school,
            'is_active': True,
        }
    )
    if created:
        clerk.set_password(f'clerk_pass_s{school.id}')
        clerk.save()
        print(f"✓ Created clerk: {clerk_username}")
    else:
        print(f"✓ Clerk exists: {clerk_username}")
    
    # Store clerk info
    clerks_data[school.id] = {
        'school': school,
        'clerk': clerk,
        'student': student,
        'username': clerk_username,
        'password': f'clerk_pass_s{school.id}',
    }
    
    # Ensure student balance exists
    balance, _ = StudentBalance.objects.get_or_create(
        student=student,
        defaults={'amount_due': Decimal('5000')}
    )
    if balance.amount_due == 0:
        balance.amount_due = Decimal('5000')
        balance.save()
    
    # Create an invoice for the student
    invoice_num = f"INV-S{school.id}-001"
    invoice, created = Invoice.objects.get_or_create(
        invoice_number=invoice_num,
        defaults={
            'student': student,
            'due_date': timezone.now().date(),
            'total_amount': Decimal('5000'),
            'status': 'sent',
            'created_by': admin_user,
        }
    )
    if created:
        print(f"✓ Created invoice: {invoice_num}")
    else:
        print(f"✓ Invoice exists: {invoice_num}")
    
    # Clerk records a payment (use get_or_create to avoid duplicate receipt numbers)
    import time
    timestamp = str(int(time.time() * 1000))[-6:]  # Last 6 digits of timestamp
    receipt_num = f'RCP-S{school.id}-{timestamp}'
    payment, created = Payment.objects.get_or_create(
        receipt_number=receipt_num,
        defaults={
            'payment_date': timezone.now(),
            'invoice': invoice,
            'student': student,
            'amount': Decimal('2000'),
            'payment_method': 'cash',
            'category': category,
            'payer_name': f'Parent of {student.username}',
            'reference_number': f'REF-S{school.id}-{timestamp}',
            'recorded_by': clerk,
        }
    )
    if created:
        print(f"✓ Clerk recorded payment: {payment.receipt_number} - Ksh {payment.amount}")
    else:
        print(f"✓ Payment exists: {payment.receipt_number} - Ksh {payment.amount}")
    
    # Update student balance
    balance.amount_due -= payment.amount
    balance.total_paid += payment.amount
    balance.last_payment_date = timezone.now()
    balance.save()
    
    # Update invoice
    invoice.amount_paid += payment.amount
    if invoice.amount_paid >= invoice.total_amount:
        invoice.status = 'paid'
    else:
        invoice.status = 'partial'
    invoice.save()
    
    print(f"✓ Updated student balance: Amount due = Ksh {balance.amount_due}\n")

print("=" * 80)
print("VERIFICATION: Testing Data Isolation Between Clerks")
print("=" * 80)

# Now test data isolation: each clerk should only see their own school's data
for school_id, clerk_info in clerks_data.items():
    school = clerk_info['school']
    clerk = clerk_info['clerk']
    
    print(f"\n--- Testing Clerk {clerk.username} (School {school.id}) ---")
    
    # Payments visible to this clerk (should be only from their school)
    clerk_payments = Payment.objects.filter(student__school=school)
    print(f"Clerk can see {clerk_payments.count()} payment(s) from their school")
    for payment in clerk_payments:
        print(f"  • Payment {payment.receipt_number}: Student {payment.student.username} - Ksh {payment.amount}")
    
    # Verify clerk cannot see payments from other schools
    other_school_payments = Payment.objects.exclude(student__school=school).filter(student__isnull=False)
    if other_school_payments.exists():
        print(f"\n⚠ WARNING: Found {other_school_payments.count()} payments from OTHER schools visible!")
        print("   This indicates a DATA ISOLATION VULNERABILITY!")
        for payment in other_school_payments[:3]:  # Show first 3
            if payment.student and payment.student.school:
                print(f"  • Payment {payment.receipt_number}: Student {payment.student.username} (School {payment.student.school.id})")
    else:
        print("✓ Confirmed: No payments from other schools visible")
    
    # Check students visible to this clerk
    students_in_school = User.objects.filter(school=school, role='student')
    print(f"Students in this school: {students_in_school.count()}")
    
    other_students = User.objects.filter(role='student').exclude(school=school)
    print(f"Students in other schools: {other_students.count()}")

print("\n" + "=" * 80)
print("DATA ISOLATION TEST RESULTS")
print("=" * 80)

# Final comprehensive check
all_payments = Payment.objects.all()
print(f"\nTotal payments in system: {all_payments.count()}")
for school_id, clerk_info in clerks_data.items():
    school_payments = all_payments.filter(student__school=school_id)
    print(f"  • School {school_id}: {school_payments.count()} payment(s)")

print("\n" + "=" * 80)
print("CLERK CREDENTIALS FOR MANUAL TESTING")
print("=" * 80)
for school_id, clerk_info in clerks_data.items():
    print(f"\nSchool {school_id} - {clerk_info['school'].name}")
    print(f"  Clerk Username: {clerk_info['username']}")
    print(f"  Clerk Password: {clerk_info['password']}")
    print(f"  Login URL: http://localhost:8000/?school_id={school_id}&u={clerk_info['username']}")

print("\n" + "=" * 80)
print("✓ Setup complete! Clerks can now login and verify their data isolation.")
print("=" * 80)
