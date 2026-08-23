"""
Test script to validate delete functionality across all modules
Covers: Invoices, Payments, Expenses, and Users
"""

import os
import django
from datetime import date
from decimal import Decimal
from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.urls import reverse

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'school_management.settings')
django.setup()

from schools.models import Invoice, Payment, Expense, StudentBalance, InvoiceItem, PaymentCategory

User = get_user_model()


class DeleteFunctionalityTest(TestCase):
    """Test all delete operations"""

    def setUp(self):
        """Create test data"""
        self.client = Client()
        
        # Create test users
        self.accounts_clerk = User.objects.create_user(
            username='clerk1',
            password='testpass123',
            role='accounts_clerk',
            first_name='John',
            last_name='Clerk'
        )
        
        self.school_admin = User.objects.create_user(
            username='admin1',
            password='testpass123',
            role='school_admin',
            first_name='Admin',
            last_name='User'
        )
        
        self.student = User.objects.create_user(
            username='student1',
            password='testpass123',
            role='student',
            first_name='Test',
            last_name='Student'
        )
        
        # Create student balance
        self.balance = StudentBalance.objects.create(
            student=self.student,
            amount_due=1000,
            total_paid=0
        )
        
        # Create test invoice
        self.invoice = Invoice.objects.create(
            invoice_number='INV-2026-00001',
            student=self.student,
            due_date=date(2026, 12, 31),
            total_amount=Decimal('1000.00'),
            amount_paid=Decimal('0.00'),
            description='School fees',
            created_by=self.accounts_clerk,
            status='sent'
        )
        
        # Create invoice item
        InvoiceItem.objects.create(
            invoice=self.invoice,
            description='School Fee',
            quantity=1,
            unit_price=Decimal('1000.00'),
            amount=Decimal('1000.00')
        )
        
        # Create payment category
        self.category = PaymentCategory.objects.create(name='School Fees')
        
        # Create test payment
        self.payment = Payment.objects.create(
            student=self.student,
            amount=Decimal('500.00'),
            payment_method='cash',
            payer_name='Parent Name',
            receipt_number='RCP-2026-00001',
            recorded_by=self.accounts_clerk,
            category=self.category
        )
        
        # Create test expense
        self.expense = Expense.objects.create(
            expense_type='utilities',
            amount=Decimal('5000.00'),
            payee_name='Electricity Company',
            description='Monthly electricity bill',
            receipt_number='UTIL-2026-00001',
            recorded_by=self.accounts_clerk
        )

    def test_invoice_delete_get_request(self):
        """Test GET request to invoice delete page"""
        self.client.login(username='clerk1', password='testpass123')
        response = self.client.get(reverse('delete_invoice_confirm', args=[self.invoice.id]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'school/accounts/delete_invoice_confirm.html')
        self.assertIn('invoice', response.context)

    def test_invoice_delete_post_request(self):
        """Test POST request to delete invoice (confirm deletion)"""
        self.client.login(username='clerk1', password='testpass123')
        initial_count = Invoice.objects.count()
        
        response = self.client.post(reverse('delete_invoice_confirm', args=[self.invoice.id]))
        
        # Check redirect
        self.assertEqual(response.status_code, 302)
        
        # Check invoice is deleted
        self.assertEqual(Invoice.objects.count(), initial_count - 1)
        
        # Check invoice doesn't exist
        with self.assertRaises(Invoice.DoesNotExist):
            Invoice.objects.get(id=self.invoice.id)

    def test_invoice_delete_denied_for_student(self):
        """Test that students cannot delete invoices"""
        self.client.login(username='student1', password='testpass123')
        response = self.client.get(reverse('delete_invoice_confirm', args=[self.invoice.id]))
        
        # Should be redirected
        self.assertEqual(response.status_code, 302)

    def test_invoice_delete_with_payments_blocked(self):
        """Test that invoice with payments cannot be deleted"""
        # Link payment to invoice
        self.payment.invoice = self.invoice
        self.payment.save()
        
        self.client.login(username='clerk1', password='testpass123')
        response = self.client.get(reverse('delete_invoice_confirm', args=[self.invoice.id]))
        
        # Should redirect because invoice has payments
        self.assertEqual(response.status_code, 302)

    def test_payment_delete_get_request(self):
        """Test GET request to payment delete page"""
        self.client.login(username='clerk1', password='testpass123')
        response = self.client.get(reverse('delete_payment_confirm', args=[self.payment.id]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'school/accounts/delete_payment_confirm.html')
        self.assertIn('payment', response.context)

    def test_payment_delete_post_request(self):
        """Test POST request to delete payment"""
        self.client.login(username='clerk1', password='testpass123')
        initial_count = Payment.objects.count()
        
        response = self.client.post(reverse('delete_payment_confirm', args=[self.payment.id]))
        
        # Check redirect
        self.assertEqual(response.status_code, 302)
        
        # Check payment is deleted
        self.assertEqual(Payment.objects.count(), initial_count - 1)

    def test_payment_delete_reverts_invoice_status(self):
        """Test that deleting payment reverts invoice status"""
        # Link payment to invoice and mark as partial
        self.payment.invoice = self.invoice
        self.payment.save()
        self.invoice.amount_paid = self.payment.amount
        self.invoice.status = 'partial'
        self.invoice.save()
        
        self.client.login(username='clerk1', password='testpass123')
        self.client.post(reverse('delete_payment_confirm', args=[self.payment.id]))
        
        # Check invoice status is reverted
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, 'sent')
        self.assertEqual(self.invoice.amount_paid, Decimal('0.00'))

    def test_expense_delete_get_request(self):
        """Test GET request to expense delete page"""
        self.client.login(username='clerk1', password='testpass123')
        response = self.client.get(reverse('delete_expense_confirm', args=[self.expense.id]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'school/accounts/delete_expense_confirm.html')
        self.assertIn('expense', response.context)

    def test_expense_delete_post_request(self):
        """Test POST request to delete expense"""
        self.client.login(username='clerk1', password='testpass123')
        initial_count = Expense.objects.count()
        
        response = self.client.post(reverse('delete_expense_confirm', args=[self.expense.id]))
        
        # Check redirect
        self.assertEqual(response.status_code, 302)
        
        # Check expense is deleted
        self.assertEqual(Expense.objects.count(), initial_count - 1)

    def test_user_delete_get_request(self):
        """Test GET request to user delete page"""
        self.client.login(username='admin1', password='testpass123')
        response = self.client.get(reverse('delete_user_confirm', args=[self.student.id]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'school/delete_user_confirm.html')
        self.assertIn('user_to_delete', response.context)

    def test_user_delete_requires_confirmation(self):
        """Test that user deletion requires name confirmation"""
        self.client.login(username='admin1', password='testpass123')
        
        # Try to delete without confirmation
        response = self.client.post(
            reverse('delete_user_confirm', args=[self.student.id]),
            {'confirm_name_1': '', 'confirm_name_2': '', 'confirm_name_3': ''}
        )
        
        # Should not delete
        self.assertTrue(User.objects.filter(id=self.student.id).exists())

    def test_user_delete_with_correct_confirmation(self):
        """Test user deletion with correct name confirmation"""
        self.client.login(username='admin1', password='testpass123')
        full_name = self.student.get_full_name()
        
        response = self.client.post(
            reverse('delete_user_confirm', args=[self.student.id]),
            {
                'confirm_name_1': full_name,
                'confirm_name_2': full_name,
                'confirm_name_3': full_name
            }
        )
        
        # Check user is deleted
        self.assertFalse(User.objects.filter(id=self.student.id).exists())

    def test_cannot_delete_own_account(self):
        """Test that user cannot delete their own account"""
        self.client.login(username='admin1', password='testpass123')
        response = self.client.get(reverse('delete_user_confirm', args=[self.school_admin.id]))
        
        # Should redirect because user is trying to delete self
        self.assertEqual(response.status_code, 302)

    def test_cannot_delete_superuser(self):
        """Test that superusers cannot be deleted"""
        superuser = User.objects.create_superuser(
            username='superadmin',
            password='testpass123',
            email='super@test.com'
        )
        
        self.client.login(username='admin1', password='testpass123')
        response = self.client.get(reverse('delete_user_confirm', args=[superuser.id]))
        
        # Should redirect because target is superuser
        self.assertEqual(response.status_code, 302)


if __name__ == '__main__':
    import unittest
    unittest.main()
