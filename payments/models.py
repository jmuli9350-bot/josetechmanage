from django.db import models
from django.conf import settings
from django.contrib.auth import get_user_model

User = get_user_model()

class MpesaPayment(models.Model):
    """Track all M-Pesa transactions"""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
    ]
    
    student = models.ForeignKey(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'})
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    phone_number = models.CharField(max_length=12)
    checkout_request_id = models.CharField(max_length=100, unique=True)
    merchant_request_id = models.CharField(max_length=100, blank=True)
    result_code = models.IntegerField(null=True, blank=True)
    result_desc = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    transaction_date = models.DateTimeField(auto_now_add=True)
    mpesa_receipt_number = models.CharField(max_length=50, blank=True)
    metadata = models.JSONField(default=dict, blank=True)  # Store invoice_id and other info
    
    def __str__(self):
        return f"{self.student.username} - {self.amount} - {self.status}"

class SwiftWalletPayment(models.Model):
    """Track SwiftWallet transactions"""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]       
            
    student = models.ForeignKey(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'})
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    phone_number = models.CharField(max_length=12)
    transaction_id = models.CharField(max_length=100, unique=True)
    reference = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    transaction_date = models.DateTimeField(auto_now_add=True)
    swift_receipt = models.CharField(max_length=100, blank=True)
    
    def __str__(self):
        return f"{self.student.username} - {self.amount} - {self.status}"
    
class PaymentTransaction(models.Model):
    """Generic payment transaction record usable by multiple gateways."""
    school = models.ForeignKey('school.School', on_delete=models.CASCADE, null=True, blank=True)
    student = models.ForeignKey(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'}, null=True, blank=True)
    invoice = models.ForeignKey('school.Invoice', on_delete=models.SET_NULL, null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    phone = models.CharField(max_length=15)
    reference = models.CharField(max_length=50)
    status = models.CharField(max_length=20, default='PENDING')  # PENDING, SUCCESS, FAILED
    transaction_id = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.school} - {self.student} - {self.amount} - {self.status}"