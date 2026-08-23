from decimal import Decimal

from django.db import models, transaction
from django.db.models import Q
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import OperationalError, ProgrammingError
from django.utils import timezone
import json
import uuid

class User(AbstractUser):
    ROLE_CHOICES = [
        ('site_admin', 'Site Administrator'),
        ('school_admin', 'School Administrator'),
        ('teacher', 'Teacher'),
        ('student', 'Student'),
        ('hod_academics', 'HOD - Academics'),
        ('hod_sports', 'HOD - Sports'),
        ('hod_counselling', 'HOD - Counselling'),
        ('accounts_clerk', 'Accounts Clerk'),
    ]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='student')
    department = models.CharField(max_length=100, blank=True)
    teacher_subjects = models.CharField(
        max_length=255,
        blank=True,
        help_text='Comma-separated list of subjects this teacher may record marks for.'
    )
    is_class_teacher = models.BooleanField(default=False)
    class_teacher_of = models.CharField(max_length=100, blank=True, help_text='Class assigned to this teacher (if class teacher)')
    class_teacher_stream = models.CharField(max_length=100, blank=True, help_text='Stream within the class (if class teacher)')
    class_name = models.CharField(max_length=100, blank=True)  # for students
    gender = models.CharField(max_length=20, blank=True)
    pathway = models.CharField(max_length=100, blank=True)
    admission_number = models.CharField(max_length=50, unique=False, null=True, blank=True, help_text='Required for students')  # for students
    birth_certificate_number = models.CharField(max_length=100, blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    parent_name = models.CharField(max_length=255, blank=True)
    parent_id_number = models.CharField(max_length=100, blank=True)
    parent_phone = models.CharField(max_length=50, blank=True)
    phone_number = models.CharField(max_length=50, blank=True)
    parent_email = models.EmailField(blank=True)
    parent_address = models.CharField(max_length=255, blank=True)
    transport_mode = models.CharField(max_length=50, blank=True, help_text='Transport mode used by the student (bus, van, walking, etc.)')
    transport_route = models.CharField(max_length=100, blank=True, help_text='Transport route or vehicle identifier')
    transport_pickup_point = models.CharField(max_length=255, blank=True, help_text='Pickup/dropoff point for the student')
    transport_contact_name = models.CharField(max_length=255, blank=True, help_text='Name of the transport contact or driver')
    transport_contact_phone = models.CharField(max_length=50, blank=True, help_text='Phone number for the transport contact')
    # Link users to a School for multi-tenancy
    school = models.ForeignKey('School', null=True, blank=True, on_delete=models.CASCADE, related_name='users')

    def clean(self):
        super().clean()
        if self.is_superuser and self.role == 'student':
            self.role = 'site_admin'

        if self.role == 'student':
            if not self.admission_number:
                raise ValidationError({'admission_number': 'Student users must have a unique admission number.'})
            if not self.class_name:
                raise ValidationError({'class_name': 'Student users must have a class assigned.'})
            if not self.birth_certificate_number:
                raise ValidationError({'birth_certificate_number': 'Birth certificate number is required for students.'})
            if self.class_name:
                class_query = SchoolClass.objects.filter(name__iexact=self.class_name)
                if self.school is not None:
                    class_query = class_query.filter(Q(school=self.school) | Q(school__isnull=True))
                else:
                    class_query = class_query.filter(school__isnull=True)
                if not class_query.exists():
                    raise ValidationError({'class_name': 'This class is not registered in the system.'})
            if self.admission_number:
                admission_filter = User.objects.filter(role='student', admission_number__iexact=self.admission_number)
                if self.school is not None:
                    admission_filter = admission_filter.filter(school=self.school)
                else:
                    admission_filter = admission_filter.filter(school__isnull=True)
                if self.pk:
                    admission_filter = admission_filter.exclude(pk=self.pk)
                if admission_filter.exists():
                    raise ValidationError({'admission_number': 'Admission number already exists for this school.'})
        if self.role in ['teacher', 'accounts_clerk', 'hod_academics', 'hod_sports', 'hod_counselling'] and self.department:
            dept_query = Department.objects.filter(name__iexact=self.department)
            if self.school is not None:
                dept_query = dept_query.filter(Q(school=self.school) | Q(school__isnull=True))
            else:
                dept_query = dept_query.filter(school__isnull=True)
            if not dept_query.exists():
                raise ValidationError({'department': 'This department is not registered in the system.'})
        if self.role == 'teacher' and self.is_class_teacher and self.class_teacher_of:
            class_teacher_query = SchoolClass.objects.filter(name__iexact=self.class_teacher_of)
            if self.school is not None:
                class_teacher_query = class_teacher_query.filter(Q(school=self.school) | Q(school__isnull=True))
            else:
                class_teacher_query = class_teacher_query.filter(school__isnull=True)
            if not class_teacher_query.exists():
                raise ValidationError({'class_teacher_of': 'The selected class teacher assignment must be a registered class.'})
        if self.role == 'teacher' and self.teacher_subjects:
            registered = {subject.name.lower() for subject in Subject.objects.all()}
            missing = [name for name in self.get_teacher_subject_list() if name.lower() not in registered]
            if missing:
                raise ValidationError({'teacher_subjects': f"These subjects are not registered: {', '.join(missing)}"})

    def save(self, *args, **kwargs):
        if self.is_superuser and self.role != 'site_admin':
            self.role = 'site_admin'
        if self.role == 'student' and not self.is_superuser and not self.admission_number:
            update_fields = kwargs.get('update_fields')
            if self._state.adding or update_fields is None or 'admission_number' in update_fields:
                raise ValidationError('Student users must have a unique admission number.')
        super().save(*args, **kwargs)

    def __str__(self):
        return self.username

    def get_teacher_subject_list(self):
        return [subject.strip() for subject in self.teacher_subjects.split(',') if subject.strip()]

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['school', 'admission_number'], name='unique_school_admission_number')
        ]
        indexes = [
            models.Index(fields=['email']),
            models.Index(fields=['role']),
        ]


class StudentBalance(models.Model):
    student = models.OneToOneField(User, on_delete=models.CASCADE, related_name='balance', limit_choices_to={'role': 'student'})
    amount_due = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    available_credit = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    last_invoice_date = models.DateTimeField(null=True, blank=True)
    last_payment_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def get_status(self):
        if self.amount_due <= 0:
            return 'PAID'
        elif self.amount_due > 0 and self.amount_due <= 5000:
            return 'PENDING'
        else:
            return 'OVERDUE'

    def __str__(self):
        return f"{self.student.get_full_name()} - Ksh {self.amount_due}"

    class Meta:
        ordering = ['-amount_due']


class Invoice(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('sent', 'Sent'),
        ('viewed', 'Viewed'),
        ('paid', 'Paid'),
        ('partial', 'Partially Paid'),
        ('overpay', 'Overpay'),
        ('overdue', 'Overdue'),
    ]
    
    invoice_number = models.CharField(max_length=50, unique=True)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='invoices', limit_choices_to={'role': 'student'})
    issue_date = models.DateTimeField(auto_now_add=True)
    due_date = models.DateField()
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='invoices_created')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Invoice {self.invoice_number} - {self.student.get_full_name()}"

    class Meta:
        ordering = ['-issue_date']

    def get_remaining_balance(self):
        return self.total_amount - self.amount_paid

    @property
    def has_accounts_clerk_payment(self):
        return self.payments.filter(recorded_by__role='accounts_clerk').exists()


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='items')
    description = models.CharField(max_length=255)
    quantity = models.IntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.description} - Ksh {self.amount}"


class PaymentCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=50, default='fa-money-bill')  # FontAwesome icon

    def __str__(self):
        return self.name

    class Meta:
        verbose_name_plural = "Payment Categories"


class Payment(models.Model):
    PAYMENT_METHOD_CHOICES = [
        ('cash', 'Cash'),
        ('check', 'Check'),
        ('bank_transfer', 'Bank Transfer'),
        ('mpesa', 'M-Pesa'),
        ('credit_card', 'Credit Card'),
        ('other', 'Other'),
    ]

    payment_date = models.DateTimeField(default=timezone.now)
    invoice = models.ForeignKey(Invoice, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='payments', limit_choices_to={'role': 'student'})
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES)
    category = models.ForeignKey(PaymentCategory, on_delete=models.SET_NULL, null=True, blank=True)
    payer_name = models.CharField(max_length=255)
    reference_number = models.CharField(max_length=100, blank=True)
    phone_number = models.CharField(max_length=50, blank=True)
    notes = models.TextField(blank=True)
    receipt_number = models.CharField(max_length=100, unique=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='payments_recorded')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Payment Ksh {self.amount} - {self.payer_name}"

    class Meta:
        ordering = ['-payment_date']
        indexes = [
            models.Index(fields=['payment_date']),
            models.Index(fields=['student']),
        ]


class InvoiceSent(models.Model):
    """Track when invoices are sent to students"""
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='sent_records')
    sent_to = models.CharField(max_length=255)  # Email or other contact
    sent_date = models.DateTimeField(auto_now_add=True)
    sent_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='invoices_sent')
    method = models.CharField(max_length=20, choices=[('email', 'Email'), ('sms', 'SMS'), ('manual', 'Manual')], default='email')
    status = models.CharField(max_length=20, choices=[('sent', 'Sent'), ('failed', 'Failed'), ('pending', 'Pending')], default='sent')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Invoice {self.invoice.invoice_number} sent to {self.sent_to} on {self.sent_date}"

    class Meta:
        ordering = ['-sent_date']
        verbose_name_plural = "Invoice Sent Records"


class Department(models.Model):
    name = models.CharField(max_length=100)
    school = models.ForeignKey('School', null=True, blank=True, on_delete=models.CASCADE, related_name='departments')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name_plural = 'Departments'
        indexes = [
            models.Index(fields=['school', 'name']),
        ]


class SchoolClass(models.Model):
    name = models.CharField(max_length=100)
    school = models.ForeignKey('School', null=True, blank=True, on_delete=models.CASCADE, related_name='classes')
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name='classes')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        indexes = [
            models.Index(fields=['school', 'name']),
        ]


class SchoolPathway(models.Model):
    school = models.ForeignKey('School', on_delete=models.CASCADE, related_name='pathways')
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['school', 'name'], name='unique_school_pathway')]
        ordering = ['name']

    def __str__(self):
        return self.name


class SchoolSettings(models.Model):
    school = models.OneToOneField(
        'School',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='settings',
        help_text='School-owned settings. A blank school is reserved for platform fallback settings.',
    )
    school_name = models.CharField(max_length=255, default='SchoolFlow Smart School')
    tagline = models.CharField(max_length=255, blank=True, default='Smart School Management')
    footer_text = models.CharField(max_length=255, blank=True, default='EduSMART')
    school_address = models.CharField(max_length=255, blank=True, default='123 Knowledge Avenue, Nairobi, Kenya')
    school_phone = models.CharField(max_length=50, blank=True, default='+254 700 000 000')
    support_whatsapp = models.CharField(max_length=50, blank=True, default='+254 712 345 678', help_text='WhatsApp support contact shown on the public landing page')
    school_email = models.EmailField(blank=True, default='info@schoolflow.ac.ke')
    school_website = models.CharField(max_length=255, blank=True, default='www.schoolflow.ac.ke')
    school_logo_url = models.URLField(blank=True, default='')
    login_page_headline = models.CharField(max_length=255, blank=True, default='Hi, Welcome Back', help_text='Headline shown on the login page')
    login_page_subtitle = models.CharField(max_length=255, blank=True, default='Enter your username and password.', help_text='Subtitle shown on the login page')
    login_display_order = models.CharField(
        max_length=20,
        choices=[('name_first', 'School Name First'), ('logo_first', 'Logo First')],
        default='name_first',
        help_text='Order in which school name and logo appear on the login page'
    )
    current_term = models.CharField(
        max_length=20,
        choices=[('Term 1', 'Term 1'), ('Term 2', 'Term 2'), ('Term 3', 'Term 3')],
        default='Term 2'
    )
    academic_year = models.CharField(max_length=20, blank=True, default='2025/2026')
    theme = models.CharField(
        max_length=20,
        choices=[
            ('heritage', 'Heritage Blue & Gold'),
            ('garden', 'Garden Green & Coral'),
        ],
        default='heritage',
        help_text='Visual theme selected by the school administrator.',
    )
    primary_color = models.CharField(max_length=7, default='#244A86')
    accent_color = models.CharField(max_length=7, default='#D6A928')
    
    # Attendance Settings
    attendance_frequency_per_day = models.IntegerField(
        default=1,
        help_text='Number of times teachers should take attendance per day (1, 2, or 3)'
    )
    
    # Finance Access Controls
    clerk_can_send_invoices = models.BooleanField(default=True, help_text='Allow accounts clerks to send invoices')
    clerk_can_record_payments = models.BooleanField(default=True, help_text='Allow accounts clerks to record payments')
    clerk_can_record_expenses = models.BooleanField(default=True, help_text='Allow accounts clerks to record expenses')
    clerk_can_delete_records = models.BooleanField(default=False, help_text='Allow accounts clerks to delete invoices/payments')
    payment_receipts_enabled = models.BooleanField(default=True, help_text='Allow students and clerks to print payment receipts')
    receipt_title = models.CharField(max_length=255, default='Payment Receipt', help_text='Title shown on printed payment receipts')
    receipt_subtitle = models.CharField(max_length=255, blank=True, default='Download or print the payment receipt for reference', help_text='Subtitle shown below the receipt title')
    receipt_footer_text = models.CharField(max_length=255, blank=True, default='This receipt is valid proof of payment. Please keep a copy for your records.', help_text='Footer note shown on receipts')
    receipt_layout_style = models.CharField(
        max_length=20,
        choices=[('standard', 'Standard'), ('compact', 'Compact'), ('modern', 'Modern')],
        default='standard',
        help_text='Layout style for the payment receipt'
    )
    # Report layout style used for student academic reports
    report_layout_style = models.CharField(
        max_length=20,
        choices=[('standard', 'Standard'), ('compact', 'Compact'), ('modern', 'Modern')],
        default='modern',
        help_text='Layout style for student academic reports'
    )
    
    # Payment Methods (stored as JSON)
    payment_methods = models.TextField(
        default='{"mpesa": true, "bank_transfer": true, "cash": true, "cheque": true}',
        help_text='Payment methods enabled (JSON format)'
    )
    
    # Clerk Dashboard Visibility (stored as JSON)
    clerk_dashboard_features = models.TextField(
        default='{"financial_summary": true, "payment_history": true, "invoice_list": true, "student_balances": true, "expense_tracking": true, "reports": true}',
        help_text='Features visible to clerk on dashboard (JSON format)'
    )
    
    # Invoice Controls
    require_invoice_approval = models.BooleanField(default=False, help_text='Require admin approval before sending invoices')
    auto_send_reminders = models.BooleanField(default=True, help_text='Automatically send payment reminders')
    reminder_days = models.IntegerField(default=7, help_text='Days before sending payment reminder')
    notification_expiry_days = models.IntegerField(default=30, help_text='Days before notifications expire and disappear from dashboards. Set 0 for never expire.')
    
    # Expense Controls
    expense_approval_required = models.BooleanField(default=True, help_text='Require approval for expenses')
    max_expense_amount = models.DecimalField(max_digits=10, decimal_places=2, default=50000, help_text='Maximum expense amount without approval')
    
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.school_name

    @classmethod
    def get_for_school(cls, school):
        if not school:
            return cls.get_current()
        settings = cls.objects.filter(school=school).first()
        if settings:
            return settings
        fallback = cls.get_current()
        defaults = {
            field.name: getattr(fallback, field.name)
            for field in cls._meta.fields
            if field.name not in {'id', 'school', 'updated_at'}
        }
        defaults['school_name'] = school.name
        return cls.objects.create(school=school, **defaults)

    @classmethod
    def get_current(cls):
        try:
            settings = cls.objects.first()
        except (OperationalError, ProgrammingError):
            return cls()
        if settings:
            return settings
        return cls()

    class Meta:
        verbose_name = 'School Settings'
        verbose_name_plural = 'School Settings'

class PlatformSettings(models.Model):
    """Site-admin-owned platform support contacts, separate from school settings."""
    support_whatsapp = models.CharField(max_length=50, blank=True, default='+254 712 345 678')
    support_phone = models.CharField(max_length=50, blank=True, default='+254 700 000 000')
    support_email = models.EmailField(blank=True, default='support@josetechmanage.com')
    footer_text = models.CharField(max_length=255, blank=True, default='EduSMART')
    notification_expiry_days = models.IntegerField(default=30)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get_current(cls):
        settings = cls.objects.first()
        return settings or cls()


class Stream(models.Model):
    name = models.CharField(max_length=100)
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name='streams')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.school_class.name} - {self.name}"

    class Meta:
        unique_together = ('name', 'school_class')


class Subject(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class Package(models.Model):
    DEFAULT_FEATURES = [
        'Student performance analytics',
        'Parent portal access',
        'Fee management',
        'Attendance tracking',
        'SMS notifications',
        'Teacher and class management',
        'Reports and dashboards',
        'Online payments',
        'Inventory and assets',
        'School branding and custom settings',
    ]

    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    maintenance_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text='Recurring maintenance and hosting fee for this package')
    lifetime_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text='One-time lifetime access fee for this package')
    duration_days = models.PositiveIntegerField(default=365, help_text='Subscription duration in days')
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def get_feature_items(self):
        items = []
        for line in (self.description or '').splitlines():
            item = line.strip()
            if not item:
                continue
            cleaned = item
            if cleaned.lower().startswith('[x] '):
                cleaned = cleaned[4:].strip()
            elif cleaned.lower().startswith('[ ] '):
                cleaned = cleaned[4:].strip()
            if cleaned:
                items.append({
                    'text': cleaned,
                    'checked': item.lower().startswith('[x]'),
                })
        return items

    def get_available_feature_items(self):
        options = []
        seen = set()
        selected = {item['text'].strip().lower(): item['checked'] for item in self.get_feature_items()}

        for feature in self.DEFAULT_FEATURES:
            text = feature.strip()
            if text.lower() not in seen:
                seen.add(text.lower())
                options.append({
                    'text': text,
                    'checked': selected.get(text.lower(), False),
                })

        for item in self.get_feature_items():
            text = item['text'].strip()
            if text.lower() not in seen:
                seen.add(text.lower())
                options.append({
                    'text': text,
                    'checked': item['checked'],
                })

        return options

    @staticmethod
    def build_description_from_checked(items):
        cleaned = []
        seen = set()
        for item in items or []:
            text = (item or '').strip()
            if not text:
                continue
            lowered = text.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            cleaned.append(f"[x] {text}")
        return "\n".join(cleaned)

    def __str__(self):
        return f"{self.name} - {self.price}"


class School(models.Model):
    name = models.CharField(max_length=255)
    sms_sender_name = models.CharField(
        max_length=100,
        default='JOSETECH_APP',
        help_text='Default sender name/site label used at the start of SMS messages.'
    )
    sms_school_name = models.CharField(
        max_length=200,
        blank=True,
        help_text='School label displayed in SMS messages. Defaults to the school name.'
    )
    sms_result_note = models.CharField(
        max_length=255,
        default='PLEASE REVISE WITH YOUR LEARNER',
        help_text='Closing message shown on result SMS notifications.'
    )
    sms_reply_notice = models.CharField(
        max_length=255,
        default='THIS SENDER DOES NOT SUPPORT REPLIES',
        help_text='Footer notice shown on all SMS messages.'
    )
    address = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    website = models.CharField(max_length=255, blank=True)
    logo = models.ImageField(upload_to='school_logos/', blank=True, null=True, help_text='School logo image')
    logo_url = models.URLField(blank=True, help_text='Fallback URL if no logo file is uploaded')
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def get_active_subscription(self):
        """Get the latest active subscription for this school"""
        return self.subscriptions.filter(active=True).order_by('-end_date').first()
    
    def is_package_expired(self):
        """Check if the school's subscription package has expired"""
        subscription = self.get_active_subscription()
        if not subscription:
            return False  # No subscription means not expired (can be set later)
        return subscription.is_expired()
    
    def can_access(self):
        """Check if school and its users can access the platform"""
        return self.is_active and not self.is_package_expired()

    def __str__(self):
        return self.name

    def delete(self, *args, **kwargs):
        # Delete the school's own users as part of removing the school. This keeps
        # the app consistent with the business rule that a school deletion removes
        # all school-scoped accounts, while unrelated users remain untouched.
        self.users.all().delete()

        # Release activation codes consumed by this school so they are no longer
        # counted as used once the school is deleted.
        ActivationCode.objects.filter(used_by=self).update(used=False, used_by=None, used_at=None)

        try:
            from django.apps import apps
            SiteAdminSchool = apps.get_model('site_admin', 'School')
            if SiteAdminSchool is not None:
                SiteAdminSchool.objects.filter(name__iexact=self.name).delete()
        except Exception:
            pass
        super().delete(*args, **kwargs)


class ActivationCode(models.Model):
    code = models.CharField(max_length=36, unique=True, default=uuid.uuid4)
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name='activation_codes')
    issued_by = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    used = models.BooleanField(default=False)
    used_by = models.ForeignKey(School, on_delete=models.SET_NULL, null=True, blank=True, related_name='activation_codes_used')
    used_at = models.DateTimeField(null=True, blank=True)

    def mark_used(self, school):
        self.used = True
        self.used_by = school
        self.used_at = timezone.now()
        self.save()

    def __str__(self):
        return f"{self.code} ({'used' if self.used else 'unused'})"


class PendingSchoolRegistration(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending activation code'),
        ('activated', 'Activated'),
        ('rejected', 'Rejected'),
    ]

    admin_full_name = models.CharField(max_length=255)
    admin_role = models.CharField(max_length=100, blank=True)
    username = models.CharField(max_length=150)
    admin_email = models.EmailField()
    admin_phone = models.CharField(max_length=50)
    password_hash = models.CharField(max_length=128)
    school_name = models.CharField(max_length=255)
    school_type = models.CharField(max_length=100, blank=True)
    school_location = models.CharField(max_length=255)
    school_address = models.TextField()
    payment_phone = models.CharField(max_length=50, blank=True)
    package = models.ForeignKey(Package, on_delete=models.PROTECT, related_name='pending_registrations')
    activation_code = models.OneToOneField(
        ActivationCode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pending_registration',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    activated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f"{self.school_name} ({self.username})"


class Subscription(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='subscriptions')
    package = models.ForeignKey(Package, on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    start_date = models.DateTimeField(default=timezone.now)
    end_date = models.DateTimeField()
    active = models.BooleanField(default=True)
    activated_by = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.end_date:
            self.end_date = self.start_date + timezone.timedelta(days=self.package.duration_days)
        super().save(*args, **kwargs)

    def is_expired(self):
        """Check if subscription has expired"""
        return timezone.now() >= self.end_date
    
    def is_active_subscription(self):
        """Check if subscription is both active and not expired"""
        return self.active and not self.is_expired()

    def __str__(self):
        return f"{self.school.name} - {self.package.name}"


class AttendanceSession(models.Model):
    STATUSES = [
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
    ]
    
    SESSION_TYPES = [
        ('morning', 'Morning'),
        ('midday', 'Midday'),
        ('afternoon', 'Afternoon'),
    ]

    school = models.ForeignKey('School', on_delete=models.CASCADE, related_name='attendance_sessions')
    teacher = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, blank=True, related_name='attendance_sessions')
    class_name = models.CharField(max_length=100)
    date = models.DateField(default=timezone.localdate)
    session_type = models.CharField(max_length=20, choices=SESSION_TYPES, default='morning')
    status = models.CharField(max_length=20, choices=STATUSES, default='draft')
    notes = models.TextField(blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('school', 'teacher', 'class_name', 'date', 'session_type')
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"Attendance {self.class_name} - {self.get_session_type_display()} on {self.date}"


class AttendanceRecord(models.Model):
    ATTENDANCE_STATUS = [
        ('present', 'Present'),
        ('absent', 'Absent'),
    ]

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name='records')
    student = models.ForeignKey('User', on_delete=models.CASCADE, related_name='attendance_records')
    status = models.CharField(max_length=20, choices=ATTENDANCE_STATUS, default='absent')
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('session', 'student')
        ordering = ['student__last_name', 'student__first_name']

    def __str__(self):
        return f"{self.student.get_full_name()} - {self.status}"


class Assessment(models.Model):
    STATUS_CHOICES = [
        ('kept', 'Kept'),
        ('submitted', 'Submitted'),
    ]

    teacher = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assessments', limit_choices_to={'role': 'teacher'})
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='assessments')
    class_name = models.CharField(max_length=100)
    assessment_type = models.CharField(max_length=100, default='Class Assessment')
    title = models.CharField(max_length=150, default='Class Assessment')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='kept')
    submitted_at = models.DateTimeField(null=True, blank=True)
    sent_to_students = models.BooleanField(default=False, help_text='Whether HOD has approved these results for student viewing')
    sent_to_students_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.subject.name} - {self.class_name} ({self.get_status_display()})"

    def clean(self):
        """Ensure that a teacher may only be assigned assessments for subjects
        listed on their `teacher_subjects` profile field. This enforces the
        same rule server-side so it cannot be bypassed via alternate entry
        points (API, admin scripts, etc.).
        """
        super().clean()
        # Only validate for users with role 'teacher'
        if self.teacher and getattr(self.teacher, 'role', None) == 'teacher':
            allowed = [s.lower() for s in (self.teacher.get_teacher_subject_list() or [])]
            if not allowed:
                raise ValidationError({'teacher': 'No subjects are assigned to this teacher. Contact admin to update the profile.'})
            if self.subject and self.subject.name.lower() not in allowed:
                raise ValidationError({'subject': 'This teacher is not authorized to record marks for the selected subject.'})

    def save(self, *args, **kwargs):
        # Run full validation before saving to enforce rules consistently
        self.full_clean()
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['-updated_at']


class StudentMark(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='marks')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='marks', limit_choices_to={'role': 'student'})
    score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    remarks = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.student.get_full_name()} - {self.score}"

    class Meta:
        unique_together = ('assessment', 'student')
        ordering = ['student__last_name', 'student__first_name']


class Assignment(models.Model):
    school = models.ForeignKey('School', on_delete=models.CASCADE, related_name='assignments')
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='assignments_created')
    title = models.CharField(max_length=200)
    instructions = models.TextField(blank=True)
    attachment = models.FileField(upload_to='assignments/%Y/%m/', blank=True, null=True)
    recipient_class = models.CharField(max_length=100, blank=True)
    recipients = models.ManyToManyField(User, blank=True, related_name='assignments_received')
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at


class AssignmentOpen(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='opens')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='assignment_opens')
    opened_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['assignment', 'student'], name='unique_assignment_open')]


class Expense(models.Model):
    EXPENSE_TYPE_CHOICES = [
        ('teacher_salary', 'Teacher Salary'),
        ('staff_salary', 'Staff Salary'),
        ('utilities', 'Utilities'),
        ('maintenance', 'Maintenance'),
        ('supplies', 'Supplies'),
        ('transport', 'Transport'),
        ('other', 'Other'),
    ]
    
    STATUS_CHOICES = [
        ('pending', 'Pending Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    expense_date = models.DateTimeField(default=timezone.now)
    expense_type = models.CharField(max_length=20, choices=EXPENSE_TYPE_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payee_name = models.CharField(max_length=255)
    description = models.TextField()
    reference_number = models.CharField(max_length=100, blank=True)
    receipt_number = models.CharField(max_length=100, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='expenses_recorded')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='approved')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.get_expense_type_display()} - Ksh {self.amount}"

    class Meta:
        ordering = ['-expense_date']
        indexes = [
            models.Index(fields=['expense_date']),
        ]


class Supplier(models.Model):
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    # Link supplier to a School to enforce multi-tenant isolation. Existing
    # suppliers will have `school=NULL` until migrated/assigned.
    school = models.ForeignKey('School', null=True, blank=True, on_delete=models.CASCADE, related_name='suppliers')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class Product(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='products')
    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=100, blank=True, null=True, unique=True)
    category = models.CharField(max_length=100, blank=True)
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.SET_NULL, related_name='products')
    purchase_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    selling_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    current_stock = models.IntegerField(default=0)
    reorder_level = models.IntegerField(default=5)
    unit = models.CharField(max_length=50, blank=True, default='pcs')
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class POSSetting(models.Model):
    """Per-school POS configuration such as default product to use in the POS terminal."""
    school = models.OneToOneField('School', on_delete=models.CASCADE, related_name='pos_setting')
    default_product = models.ForeignKey('Product', null=True, blank=True, on_delete=models.SET_NULL, related_name='pos_default_for')
    included_products = models.ManyToManyField('Product', blank=True, related_name='pos_included_in')
    show_net_income = models.BooleanField(default=True, help_text='Show net income on POS dashboard')
    low_stock_notification_level = models.IntegerField(default=5, help_text='Notify when product stock is at or below this level')
    pos_categories = models.JSONField(default=list, blank=True, help_text='Custom POS product categories defined by the school')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


# ==================== SMS MANAGEMENT MODELS ====================

class SMSProvider(models.Model):
    """SMS Service Provider Configuration (for Site Admin only)"""
    PROVIDER_CHOICES = [
        ('twilio', 'Twilio'),
        ('africastalking', 'Africa\'s Talking'),
        ('nexmo', 'Nexmo/Vonage'),
        ('custom', 'Custom Provider'),
    ]

    provider_name = models.CharField(max_length=50, choices=PROVIDER_CHOICES)
    api_key = models.CharField(max_length=255)
    api_secret = models.CharField(max_length=255, blank=True)
    sender_id = models.CharField(max_length=50, help_text='Default sender ID or phone number')
    balance_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text='Site admin balance available for provider purchase credits.'
    )
    sms_balance = models.IntegerField(
        default=0,
        help_text='Total SMS stock remaining for the site admin provider account.'
    )
    is_active = models.BooleanField(default=True)
    base_url = models.URLField(blank=True, help_text='API endpoint URL if using custom provider')
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "SMS Provider"
        verbose_name_plural = "SMS Providers"

    def calculate_sms_balance(self):
        """Return the cached provider credit stock.

        The provider balance is already a count of SMS credits. The configured
        SMS rate is the school's sale price and must not be used here.
        """
        return max(self.sms_balance, 0)

    def update_sms_balance(self):
        self.sms_balance = self.calculate_sms_balance()
        self.save(update_fields=['sms_balance'])

    def has_sufficient_balance(self, num_sms):
        return self.sms_balance >= num_sms

    def deduct_balance(self, num_sms):
        """Reduce cached provider credit stock after transferring credits."""
        if num_sms <= 0:
            return False
        try:
            if self.sms_balance < num_sms:
                return False
            self.sms_balance = max(self.sms_balance - num_sms, 0)
            self.save(update_fields=['sms_balance', 'updated_at'])
            return True
        except Exception:
            return False

    def add_balance(self, amount):
        """Increase the provider stock when the site admin buys SMS wholesale."""
        try:
            amount = Decimal(str(amount))
            if amount <= 0:
                return False
            self.balance_amount += amount
            self.save(update_fields=['balance_amount'])
            self.update_sms_balance()
            return True
        except Exception:
            return False

    @classmethod
    def get_active_provider(cls):
        return cls.objects.filter(is_active=True).order_by('-created_at').first()

    def __str__(self):
        return f"{self.get_provider_name_display()} ({self.sender_id})"


class SMSRate(models.Model):
    """SMS Rate Configuration (set by Site Admin for tenant usage)"""
    rate_per_sms = models.DecimalField(
        max_digits=10, 
        decimal_places=4, 
        help_text='Cost per SMS (e.g., 1.50 means 1.50 currency units per SMS)'
    )
    minimum_recharge = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=100,
        help_text='Minimum amount schools can recharge'
    )
    maximum_recharge = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=10000,
        help_text='Maximum amount schools can recharge at once'
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name_plural = "SMS Rates"
    
    def __str__(self):
        return f"SMS Rate: KES {self.rate_per_sms}/SMS"


class SchoolSMSWallet(models.Model):
    """SMS Wallet for each School Tenant"""
    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name='sms_wallet')
    
    balance_amount = models.DecimalField(
        max_digits=12, 
        decimal_places=2, 
        default=0,
        help_text='Available balance in currency'
    )
    sms_balance = models.IntegerField(
        default=0,
        help_text='Number of SMS available based on current balance and rate'
    )
    
    total_recharged = models.DecimalField(
        max_digits=12, 
        decimal_places=2, 
        default=0,
        help_text='Total amount recharged to wallet (lifetime)'
    )
    total_sms_sent = models.IntegerField(
        default=0,
        help_text='Total SMS sent (lifetime)'
    )
    total_sms_spent = models.DecimalField(
        max_digits=12, 
        decimal_places=2, 
        default=0,
        help_text='Total amount spent on SMS (lifetime)'
    )
    
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def calculate_sms_balance(self):
        """Return the actual credits held by this school wallet."""
        return max(self.sms_balance, 0)
    
    def update_sms_balance(self):
        """Keep the explicit credit count normalized without recalculating it."""
        self.sms_balance = max(self.sms_balance, 0)
        self.save(update_fields=['sms_balance'])
    
    def has_sufficient_balance(self, num_sms):
        """Check if wallet has enough balance for SMS count"""
        return self.sms_balance >= num_sms
    
    def deduct_balance(self, num_sms):
        """Deduct the exact number of SMS sent from the wallet credits."""
        try:
            if num_sms > 0 and self.sms_balance >= num_sms:
                self.sms_balance -= num_sms
                self.total_sms_sent += num_sms
                self.save(update_fields=[
                    'sms_balance', 'total_sms_sent', 'updated_at',
                ])
                return True
        except Exception as e:
            print(f"Error deducting balance: {e}")
        return False
    
    def __str__(self):
        return f"{self.school.name} - SMS Wallet"
    
    class Meta:
        verbose_name = "School SMS Wallet"


class SMSTransaction(models.Model):
    """SMS Wallet Recharge Transactions"""
    PAYMENT_METHOD_CHOICES = [
        ('mpesa', 'M-Pesa'),
        ('bank_transfer', 'Bank Transfer'),
        ('card', 'Credit/Debit Card'),
        ('manual', 'Manual Admin Credit'),
    ]
    
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
    ]
    
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='sms_transactions')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    sms_credits = models.IntegerField(help_text='Number of SMS credits added')
    rate_per_sms = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text='SMS rate used when this recharge was requested')
    
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    transaction_id = models.CharField(max_length=100, unique=True)
    reference_code = models.CharField(max_length=50, blank=True)
    
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='sms_recharges')
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='sms_recharges_approved')
    
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    def mark_completed(self, admin_user=None):
        """Transfer paid SMS credits from the live provider stock to a school."""
        if self.status != 'completed':
            with transaction.atomic():
                provider = SMSProvider.get_active_provider()
                if not provider:
                    return False
                provider = SMSProvider.objects.select_for_update().get(pk=provider.pk)

                if provider.provider_name == 'africastalking':
                    from school.communication_service import CommunicationService

                    live_balance = CommunicationService.get_africastalking_balance(provider)
                    if live_balance is None:
                        return False
                    provider.sms_balance = max(int(live_balance), 0)
                    provider.save(update_fields=['sms_balance', 'updated_at'])

                if not provider.has_sufficient_balance(self.sms_credits):
                    return False

                wallet = SchoolSMSWallet.objects.select_for_update().get(school=self.school)
                if not provider.deduct_balance(self.sms_credits):
                    return False

                self.status = 'completed'
                self.completed_at = timezone.now()
                self.approved_by = admin_user
                self.save()

                wallet.balance_amount += self.amount
                wallet.sms_balance += self.sms_credits
                wallet.total_recharged += self.amount
                wallet.save(update_fields=[
                    'balance_amount', 'sms_balance', 'total_recharged', 'updated_at',
                ])
                return True
    
    def __str__(self):
        return f"{self.school.name} - KES {self.amount} ({self.status})"
    
    class Meta:
        ordering = ['-created_at']


class SMSMessage(models.Model):
    """Log of SMS Messages Sent"""
    RECIPIENT_TYPE_CHOICES = [
        ('student', 'Student'),
        ('teacher', 'Teacher'),
        ('parent', 'Parent'),
        ('staff', 'Staff'),
        ('custom', 'Custom Phone Number'),
        ('group', 'Group'),
    ]
    
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('sent', 'Sent'),
        ('delivered', 'Delivered'),
        ('failed', 'Failed'),
        ('queued', 'Queued'),
    ]
    
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='sms_messages')
    
    # Message content
    message_text = models.TextField()
    subject = models.CharField(max_length=255, blank=True)
    
    # Recipients info
    recipient_type = models.CharField(max_length=20, choices=RECIPIENT_TYPE_CHOICES)
    recipient_phone = models.CharField(max_length=20)  # Recipient phone number
    recipient_name = models.CharField(max_length=255, blank=True)
    
    # Targeting info
    target_class = models.CharField(max_length=100, blank=True, help_text='Class if sent to class students')
    target_department = models.CharField(max_length=100, blank=True, help_text='Department if sent to department')
    target_group = models.CharField(max_length=255, blank=True, help_text='Group/category name')
    
    # Batch sending
    batch_id = models.CharField(max_length=100, blank=True, help_text='Batch ID if part of bulk send')
    
    # Sending details
    sent_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='sms_sent')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    
    # SMS cost
    sms_count = models.IntegerField(default=1, help_text='Number of SMS credits used (for long messages)')
    cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    
    # Provider response
    provider_message_id = models.CharField(max_length=255, blank=True)
    provider_status = models.CharField(max_length=50, blank=True)
    error_message = models.TextField(blank=True)
    
    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['school', '-created_at']),
            models.Index(fields=['batch_id']),
            models.Index(fields=['status']),
        ]
    
    def __str__(self):
        return f"SMS to {self.recipient_phone} - {self.status}"


class SMSTemplate(models.Model):
    """Pre-defined SMS Templates for Schools"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='sms_templates')
    
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    template_text = models.TextField(
        help_text='SMS template. Use {{variable}} for placeholders like {{student_name}}, {{parent_name}}, {{amount}}'
    )
    
    category = models.CharField(
        max_length=50,
        choices=[
            ('payment', 'Payment/Fees'),
            ('attendance', 'Attendance'),
            ('grades', 'Grades/Results'),
            ('event', 'Event/Announcement'),
            ('discipline', 'Discipline'),
            ('transport', 'Transport'),
            ('other', 'Other'),
        ],
        default='other'
    )
    
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['category', 'name']
    
    def __str__(self):
        return f"{self.name}"

    def __str__(self):
        return f"POS settings for {self.school.name}"

    class Meta:
        verbose_name = 'POS Setting'
        verbose_name_plural = 'POS Settings'


class Purchase(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='purchases')
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.SET_NULL, related_name='purchases')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='purchases')
    quantity = models.PositiveIntegerField(default=0)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    purchase_date = models.DateTimeField(default=timezone.now)
    reference_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, related_name='purchases_recorded')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.total_cost = self.unit_cost * self.quantity
        old = None
        if self.pk:
            old = Purchase.objects.filter(pk=self.pk).first()
        super().save(*args, **kwargs)

        if old is None:
            self.product.current_stock += self.quantity
        else:
            if old.product_id == self.product_id:
                self.product.current_stock += (self.quantity - old.quantity)
            else:
                old.product.current_stock = max(0, old.product.current_stock - old.quantity)
                old.product.save(update_fields=['current_stock'])
                self.product.current_stock += self.quantity
        self.product.save(update_fields=['current_stock'])

    def __str__(self):
        return f"{self.quantity} x {self.product.name} - Ksh {self.total_cost}"

    class Meta:
        ordering = ['-purchase_date']


class Sale(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='sales')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='sales')
    student = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, blank=True, related_name='product_sales', limit_choices_to={'role': 'student'})
    buyer_name = models.CharField(max_length=255, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sale_date = models.DateTimeField(default=timezone.now)
    reference_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    sold_by = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, related_name='sales_recorded')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.total_amount = self.unit_price * self.quantity
        old = None
        if self.pk:
            old = Sale.objects.filter(pk=self.pk).first()
        if old is None:
            if self.quantity > self.product.current_stock:
                raise ValidationError('Not enough stock available for this sale.')
        super().save(*args, **kwargs)

        if old is None:
            self.product.current_stock = max(0, self.product.current_stock - self.quantity)
        else:
            if old.product_id == self.product_id:
                self.product.current_stock += old.quantity - self.quantity
            else:
                old.product.current_stock += old.quantity
                old.product.save(update_fields=['current_stock'])
                self.product.current_stock = max(0, self.product.current_stock - self.quantity)
        self.product.save(update_fields=['current_stock'])

    def __str__(self):
        buyer = self.student.get_full_name() if self.student else self.buyer_name or 'Buyer'
        return f"{self.quantity} x {self.product.name} sold to {buyer}"

    class Meta:
        ordering = ['-sale_date']


class Notification(models.Model):
    """Simple per-user notification stored for explicit recipients."""
    message = models.TextField()
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='notifications_created')
    recipients = models.ManyToManyField(User, related_name='notifications')
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    def __str__(self):
        return f"Notification by {self.created_by} at {self.created_at}: {self.message[:40]}"

    @property
    def subject(self):
        msg = (self.message or '').lower()
        if 'invoice' in msg:
            return 'Issue Invoice'
        if 'payment' in msg or 'paid' in msg:
            return 'Record Payment'
        if 'expense' in msg:
            return 'Record Expense'
        if 'transcript' in msg:
            return 'Issue Transcript'
        if 'assessment' in msg or 'results' in msg:
            return 'Academic Results'
        if 'student admitted' in msg or 'admitted' in msg or 'admission' in msg:
            return 'Student Admission'
        if 'subscription' in msg or 'expiry' in msg or 'expired' in msg or 'renew' in msg:
            return 'Subscription'
        if 'notification' in msg and 'sent' in msg:
            return 'Send Notification'
        if 'activate' in msg or 'activated' in msg:
            return 'Activate School'
        if 'register' in msg and 'school' in msg:
            return 'Register School'
        if 'package' in msg:
            return 'Package Update'
        return self.message.split('.')[0][:60]

    class Meta:
        ordering = ['-created_at']
