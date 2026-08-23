from django.db import models
from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal
import uuid
from datetime import date, timedelta

User = get_user_model()

class FeeStructure(models.Model):
    """Define fee structure for different classes"""
    TERM_CHOICES = [
        ('term1', 'Term 1'),
        ('term2', 'Term 2'),
        ('term3', 'Term 3'),
    ]
    
    class_name = models.CharField(max_length=50)  # Grade 1, Grade 2, etc.
    term = models.CharField(max_length=10, choices=TERM_CHOICES)
    academic_year = models.CharField(max_length=9)  # 2024-2025
    
    tuition_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    activity_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    library_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    sports_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    transport_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    boarding_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    exam_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    development_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    late_payment_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    
    total_fees = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def save(self, *args, **kwargs):
        self.total_fees = (
            self.tuition_fee + self.activity_fee + self.library_fee + 
            self.sports_fee + self.transport_fee + self.boarding_fee + 
            self.exam_fee + self.development_fee + self.late_payment_fee
        )
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.class_name} - {self.academic_year} - {self.get_term_display()}"
    
    class Meta:
        unique_together = ['class_name', 'term', 'academic_year']

class StudentLedger(models.Model):
    """Complete ledger for each student"""
    student = models.OneToOneField(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'})
    admission_number = models.CharField(max_length=20, unique=True)
    class_name = models.CharField(max_length=50)
    academic_year = models.CharField(max_length=9)
    
    # Financial summary
    total_fees_due = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_waiver = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_penalty = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    
    # Status
    STATUS_CHOICES = [
        ('paid', 'Fully Paid'),
        ('partial', 'Partial Payment'),
        ('pending', 'No Payment'),
        ('overdue', 'Overdue'),
        ('scholarship', 'On Scholarship'),
        ('exempted', 'Fees Exempted'),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    # Dates
    last_payment_date = models.DateField(null=True, blank=True)
    due_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    
    def update_balances(self):
        self.total_balance = self.total_fees_due - (self.total_paid + self.total_discount + self.total_waiver)
        if self.total_balance <= 0:
            self.status = 'paid'
            self.total_balance = 0
        elif self.total_paid > 0:
            self.status = 'partial'
        
        # Check if overdue
        if date.today() > self.due_date and self.total_balance > 0:
            self.status = 'overdue'
        
        self.save()
    
    def __str__(self):
        return f"{self.student.get_full_name()} - Balance: {self.total_balance}"
    
    class Meta:
        ordering = ['-created_at']

class Transaction(models.Model):
    """All financial transactions"""
    TRANSACTION_TYPES = [
        ('fee_payment', 'Fee Payment'),
        ('expense', 'Expense'),
        ('salary', 'Salary Payment'),
        ('refund', 'Refund'),
        ('scholarship', 'Scholarship'),
        ('waiver', 'Fee Waiver'),
        ('penalty', 'Late Penalty'),
        ('other', 'Other'),
    ]
    
    PAYMENT_METHODS = [
        ('cash', 'Cash'),
        ('bank', 'Bank Transfer'),
        ('mpesa', 'M-Pesa'),
        ('cheque', 'Cheque'),
        ('card', 'Credit/Debit Card'),
    ]
    
    transaction_id = models.CharField(max_length=50, unique=True, editable=False)
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHODS, blank=True, null=True)
    
    # For student-related transactions
    student = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, 
                                limit_choices_to={'role': 'student'}, related_name='transactions')
    
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    description = models.TextField()
    
    # Receipt/Reference info
    receipt_number = models.CharField(max_length=50, blank=True)
    bank_reference = models.CharField(max_length=100, blank=True)
    cheque_number = models.CharField(max_length=50, blank=True)
    mpesa_code = models.CharField(max_length=50, blank=True)
    
    # Financial tracking
    balance_after = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    
    # Metadata
    date = models.DateField(auto_now_add=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, 
                                    related_name='recorded_transactions')
    notes = models.TextField(blank=True)
    
    def save(self, *args, **kwargs):
        if not self.transaction_id:
            import time
            self.transaction_id = f"TRX{int(time.time())}{uuid.uuid4().hex[:6].upper()}"
        
        if not self.receipt_number and self.transaction_type == 'fee_payment':
            self.receipt_number = f"RCP{self.date.strftime('%Y%m%d')}{uuid.uuid4().hex[:4].upper()}"
        
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.transaction_id} - {self.transaction_type} - {self.amount}"
    
    class Meta:
        ordering = ['-date']

class Invoice(models.Model):
    """Invoice management"""
    INVOICE_STATUS = [
        ('draft', 'Draft'),
        ('sent', 'Sent'),
        ('paid', 'Paid'),
        ('overdue', 'Overdue'),
        ('cancelled', 'Cancelled'),
    ]
    
    invoice_number = models.CharField(max_length=50, unique=True, editable=False)
    student = models.ForeignKey(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'})
    term = models.CharField(max_length=10)
    academic_year = models.CharField(max_length=9)
    
    # Invoice details
    items = models.JSONField(default=list)  # List of fee items
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    penalty = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    balance_due = models.DecimalField(max_digits=10, decimal_places=2)
    
    # Dates
    issue_date = models.DateField(auto_now_add=True)
    due_date = models.DateField()
    paid_date = models.DateField(null=True, blank=True)
    
    status = models.CharField(max_length=20, choices=INVOICE_STATUS, default='draft')
    
    # Additional info
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, 
                                   related_name='created_invoices')
    
    def save(self, *args, **kwargs):
        if not self.invoice_number:
            import time
            self.invoice_number = f"INV{int(time.time())}{uuid.uuid4().hex[:4].upper()}"
        
        self.balance_due = self.total_amount - self.amount_paid
        
        # Update status based on payment
        if self.balance_due <= 0:
            self.status = 'paid'
            self.paid_date = date.today()
        elif date.today() > self.due_date and self.balance_due > 0:
            self.status = 'overdue'
        
        super().save(*args, **kwargs)
        
        # Update student ledger
        if self.student:
            ledger, _ = StudentLedger.objects.get_or_create(
                student=self.student,
                defaults={
                    'admission_number': self.student.admission_number,
                    'class_name': self.student.student_class,
                    'academic_year': self.academic_year,
                    'due_date': self.due_date
                }
            )
            ledger.total_fees_due = self.total_amount
            ledger.update_balances()
    
    def __str__(self):
        return f"{self.invoice_number} - {self.student.get_full_name()}"

class Receipt(models.Model):
    """Payment receipts"""
    receipt_number = models.CharField(max_length=50, unique=True, editable=False)
    student = models.ForeignKey(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'})
    transaction = models.OneToOneField(Transaction, on_delete=models.CASCADE)
    
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20)
    
    receipt_date = models.DateField(auto_now_add=True)
    generated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    pdf_file = models.FileField(upload_to='receipts/', blank=True, null=True)
    
    def save(self, *args, **kwargs):
        if not self.receipt_number:
            import time
            self.receipt_number = f"RCP{int(time.time())}{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)
    
    def __str__(self):
        return self.receipt_number

class SchoolExpense(models.Model):
    """Track all school expenses"""
    CATEGORY_CHOICES = [
        ('salaries', 'Staff Salaries'),
        ('utilities', 'Utilities (Electricity, Water)'),
        ('maintenance', 'Building Maintenance'),
        ('equipment', 'Equipment Purchase'),
        ('supplies', 'Stationery & Supplies'),
        ('sports', 'Sports Equipment'),
        ('events', 'School Events'),
        ('transport', 'Transport & Fuel'),
        ('training', 'Staff Training'),
        ('software', 'Software & Licenses'),
        ('other', 'Other Expenses'),
    ]
    
    expense_id = models.CharField(max_length=50, unique=True, editable=False)
    description = models.TextField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    date = models.DateField()
    
    # Supporting documents
    receipt = models.FileField(upload_to='expenses/', blank=True, null=True)
    invoice_number = models.CharField(max_length=100, blank=True)
    vendor_name = models.CharField(max_length=200, blank=True)
    
    # Approval
    STATUS_CHOICES = [
        ('pending', 'Pending Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('paid', 'Paid'),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, 
                                    related_name='approved_expenses')
    approval_date = models.DateField(null=True, blank=True)
    approval_notes = models.TextField(blank=True)
    
    # Record keeping
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                    related_name='recorded_expenses')
    created_at = models.DateTimeField(auto_now_add=True)
    
    def save(self, *args, **kwargs):
        if not self.expense_id:
            import time
            self.expense_id = f"EXP{int(time.time())}{uuid.uuid4().hex[:4].upper()}"
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.expense_id} - {self.description[:50]}"

class Budget(models.Model):
    """Annual budget planning"""
    academic_year = models.CharField(max_length=9)
    category = models.CharField(max_length=50, choices=SchoolExpense.CATEGORY_CHOICES)
    allocated_amount = models.DecimalField(max_digits=12, decimal_places=2)
    spent_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    remaining_amount = models.DecimalField(max_digits=12, decimal_places=2, editable=False)
    
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def save(self, *args, **kwargs):
        self.remaining_amount = self.allocated_amount - self.spent_amount
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.academic_year} - {self.category}"

class FeeDiscount(models.Model):
    """Manage discounts and scholarships"""
    DISCOUNT_TYPES = [
        ('scholarship', 'Scholarship'),
        ('sibling', 'Sibling Discount'),
        ('early_payment', 'Early Payment'),
        ('staff', 'Staff Child'),
        ('special', 'Special Consideration'),
    ]
    
    student = models.ForeignKey(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'})
    discount_type = models.CharField(max_length=20, choices=DISCOUNT_TYPES)
    percentage = models.DecimalField(max_digits=5, decimal_places=2, 
                                     validators=[MinValueValidator(0), MaxValueValidator(100)])
    amount = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    reason = models.TextField()
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    valid_from = models.DateField()
    valid_until = models.DateField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.student.get_full_name()} - {self.discount_type} - {self.percentage}%"

class PaymentPlan(models.Model):
    """Installment payment plans"""
    student = models.ForeignKey(User, on_delete=models.CASCADE, limit_choices_to={'role': 'student'})
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    number_of_installments = models.IntegerField()
    installment_amount = models.DecimalField(max_digits=10, decimal_places=2)
    
    installments = models.JSONField(default=list)  # List of due dates and amounts
    current_installment = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    
    def __str__(self):
        return f"Payment Plan - {self.student.get_full_name()}"