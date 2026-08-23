

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import (
    User, StudentBalance, Invoice, InvoiceItem, Payment, 
    PaymentCategory, Expense, InvoiceSent, Notification,
    Subject, Assessment, StudentMark, Department, Stream, SchoolClass,
    SchoolSettings, Package, School, ActivationCode, Subscription,
    AttendanceSession, AttendanceRecord, Supplier, Product, POSSetting,
    SMSProvider, SMSRate, SchoolSMSWallet, SMSTransaction, SMSMessage, SMSTemplate
)

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'email')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
        ('School Info', {'fields': ('role', 'department', 'class_name', 'admission_number', 'birth_certificate_number', 'date_of_birth', 'parent_name', 'parent_id_number', 'parent_phone', 'parent_email', 'parent_address')}),
    )
    list_display = ('username', 'first_name', 'last_name', 'role', 'email', 'is_staff')
    list_filter = ('role', 'is_staff', 'is_active', 'date_joined')


@admin.register(StudentBalance)
class StudentBalanceAdmin(admin.ModelAdmin):
    list_display = ('get_student_name', 'amount_due', 'total_paid', 'get_status', 'updated_at')
    list_filter = ('created_at', 'updated_at')
    search_fields = ('student__first_name', 'student__last_name', 'student__username')
    readonly_fields = ('created_at', 'updated_at', 'get_status')

    def get_student_name(self, obj):
        return obj.student.get_full_name()
    get_student_name.short_description = 'Student'


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('invoice_number', 'get_student_name', 'total_amount', 'amount_paid', 'status', 'due_date')
    list_filter = ('status', 'issue_date', 'due_date')
    search_fields = ('invoice_number', 'student__first_name', 'student__last_name')
    readonly_fields = ('issue_date', 'created_at', 'updated_at')
    fieldsets = (
        ('Invoice Info', {'fields': ('invoice_number', 'student', 'status')}),
        ('Amounts', {'fields': ('total_amount', 'amount_paid')}),
        ('Dates', {'fields': ('issue_date', 'due_date')}),
        ('Details', {'fields': ('description', 'notes', 'created_by')}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    def get_student_name(self, obj):
        return obj.student.get_full_name()
    get_student_name.short_description = 'Student'


@admin.register(InvoiceItem)
class InvoiceItemAdmin(admin.ModelAdmin):
    list_display = ('description', 'quantity', 'unit_price', 'amount', 'get_invoice_number')
    list_filter = ('invoice',)
    search_fields = ('description', 'invoice__invoice_number')

    def get_invoice_number(self, obj):
        return obj.invoice.invoice_number
    get_invoice_number.short_description = 'Invoice'


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('receipt_number', 'get_student_name', 'amount', 'payment_method', 'payment_date')
    list_filter = ('payment_method', 'payment_date', 'category')
    search_fields = ('receipt_number', 'student__first_name', 'student__last_name', 'payer_name')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Payment Info', {'fields': ('receipt_number', 'student', 'invoice')}),
        ('Amount & Method', {'fields': ('amount', 'payment_method')}),
        ('Payer Details', {'fields': ('payer_name', 'reference_number')}),
        ('Additional', {'fields': ('category', 'notes', 'recorded_by')}),
        ('Timestamps', {'fields': ('payment_date', 'created_at', 'updated_at'), 'classes': ('collapse',)}),
    )

    def get_student_name(self, obj):
        return obj.student.get_full_name()
    get_student_name.short_description = 'Student'


@admin.register(PaymentCategory)
class PaymentCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')
    search_fields = ('name',)


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ('expense_type', 'payee_name', 'amount', 'expense_date')
    list_filter = ('expense_type', 'expense_date')
    search_fields = ('payee_name', 'description', 'reference_number')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Expense Info', {'fields': ('expense_type', 'amount')}),
        ('Payee', {'fields': ('payee_name', 'reference_number')}),
        ('Description', {'fields': ('description',)}),
        ('Receipt', {'fields': ('receipt_number',)}),
        ('Recorded By', {'fields': ('recorded_by',)}),
        ('Timestamps', {'fields': ('expense_date', 'created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(InvoiceSent)
class InvoiceSentAdmin(admin.ModelAdmin):
    list_display = ('get_invoice_number', 'sent_to', 'method', 'status', 'sent_date', 'sent_by')
    list_filter = ('method', 'status', 'sent_date')
    search_fields = ('invoice__invoice_number', 'sent_to', 'sent_by__username')
    readonly_fields = ('created_at',)
    fieldsets = (
        ('Invoice', {'fields': ('invoice',)}),
        ('Send Details', {'fields': ('sent_to', 'method', 'status')}),
        ('Metadata', {'fields': ('sent_by', 'sent_date')}),
        ('Notes', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )

    def get_invoice_number(self, obj):
        return obj.invoice.invoice_number
    get_invoice_number.short_description = 'Invoice Number'


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at', 'updated_at')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at', 'updated_at')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Stream)
class StreamAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at', 'updated_at')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin):
    list_display = ('name', 'department', 'created_at')
    search_fields = ('name', 'department__name')
    list_filter = ('department',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(SchoolSettings)
class SchoolSettingsAdmin(admin.ModelAdmin):
    list_display = ('school_name', 'school_email', 'school_phone', 'updated_at')
    readonly_fields = ('updated_at',)


@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    list_display = ('name', 'price', 'duration_days', 'created_at')
    search_fields = ('name',)
    actions = ['issue_activation_code']

    def issue_activation_code(self, request, queryset):
        # create one activation code per selected package and show a message
        created = []
        for pkg in queryset:
            code = ActivationCode.objects.create(package=pkg, issued_by=request.user)
            created.append(str(code.code))
        self.message_user(request, f'Created activation codes: {", ".join(created)}')
    issue_activation_code.short_description = 'Issue activation code for selected package'


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'phone', 'is_active', 'created_at')
    search_fields = ('name', 'email')


@admin.register(ActivationCode)
class ActivationCodeAdmin(admin.ModelAdmin):
    list_display = ('code', 'package', 'used', 'issued_by', 'created_at', 'used_at')
    list_filter = ('used', 'package')
    search_fields = ('code',)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ('school', 'package', 'start_date', 'end_date', 'active')
    list_filter = ('active', 'package')


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    list_display = ('assessment_type', 'teacher', 'subject', 'class_name', 'status', 'submitted_at', 'updated_at')
    list_filter = ('status', 'class_name', 'subject')
    search_fields = ('assessment_type', 'teacher__username', 'class_name', 'subject__name')
    readonly_fields = ('created_at', 'updated_at', 'submitted_at')


@admin.register(StudentMark)
class StudentMarkAdmin(admin.ModelAdmin):
    list_display = ('get_student_name', 'assessment', 'score', 'updated_at')
    list_filter = ('assessment__subject', 'assessment__class_name')
    search_fields = ('student__first_name', 'student__last_name', 'assessment__assessment_type')
    readonly_fields = ('created_at', 'updated_at')

    def get_student_name(self, obj):
        return obj.student.get_full_name()
    get_student_name.short_description = 'Student'


@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):
    list_display = ('class_name', 'date', 'teacher', 'status', 'submitted_at', 'created_at')
    list_filter = ('status', 'date', 'class_name')
    search_fields = ('class_name', 'teacher__username', 'teacher__first_name', 'teacher__last_name')
    readonly_fields = ('created_at', 'updated_at', 'submitted_at')
    fieldsets = (
        ('Session Info', {'fields': ('class_name', 'date', 'teacher', 'status')}),
        ('Details', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('submitted_at', 'created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('get_student_name', 'session', 'status', 'created_at')
    list_filter = ('status', 'session__date', 'session__class_name')
    search_fields = ('student__first_name', 'student__last_name', 'session__class_name')
    readonly_fields = ('created_at', 'updated_at')

    def get_student_name(self, obj):
        return obj.student.get_full_name()
    get_student_name.short_description = 'Student'


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('get_message_preview', 'created_by', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('message', 'created_by__username', 'recipients__username')
    readonly_fields = ('created_at',)
    fieldsets = (
        ('Notification Info', {'fields': ('message', 'created_by')}),
        ('Recipients', {'fields': ('recipients',)}),
        ('Status', {'fields': ('is_read',)}),
        ('Timestamps', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )
    
    def get_message_preview(self, obj):
        return obj.message[:50] + '...' if len(obj.message) > 50 else obj.message
    get_message_preview.short_description = 'Message'


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'contact_person', 'phone', 'email', 'created_at')
    search_fields = ('name', 'contact_person', 'email', 'phone')
    list_filter = ('created_at', 'updated_at')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Supplier Info', {'fields': ('name', 'school')}),
        ('Contact Details', {'fields': ('contact_person', 'phone', 'email')}),
        ('Address & Notes', {'fields': ('address', 'notes')}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'sku', 'category', 'current_stock', 'purchase_price', 'selling_price', 'is_active', 'created_at')
    search_fields = ('name', 'sku', 'category')
    list_filter = ('is_active', 'category', 'created_at')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Basic Info', {'fields': ('school', 'name', 'sku', 'category')}),
        ('Supplier', {'fields': ('supplier',)}),
        ('Pricing', {'fields': ('purchase_price', 'selling_price')}),
        ('Stock Management', {'fields': ('current_stock', 'reorder_level', 'unit')}),
        ('Details', {'fields': ('description', 'is_active')}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(POSSetting)
class POSSettingAdmin(admin.ModelAdmin):
    list_display = ('school', 'show_net_income', 'low_stock_notification_level', 'created_at')
    search_fields = ('school__name',)
    list_filter = ('show_net_income', 'created_at')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('POS Configuration', {'fields': ('school',)}),
        ('Product Settings', {'fields': ('default_product', 'included_products')}),
        ('Display Options', {'fields': ('show_net_income', 'low_stock_notification_level')}),
        ('Categories', {'fields': ('pos_categories',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


# ==================== SMS ADMIN REGISTRATIONS ====================

@admin.register(SMSProvider)
class SMSProviderAdmin(admin.ModelAdmin):
    list_display = ('provider_name', 'sender_id', 'is_active', 'created_at')
    list_filter = ('is_active', 'provider_name', 'created_at')
    search_fields = ('provider_name', 'sender_id')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Provider Info', {'fields': ('provider_name', 'sender_id', 'is_active')}),
        ('API Configuration', {'fields': ('api_key', 'api_secret', 'base_url')}),
        ('Notes', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(SMSRate)
class SMSRateAdmin(admin.ModelAdmin):
    list_display = ('rate_per_sms', 'minimum_recharge', 'maximum_recharge', 'is_active', 'created_at')
    list_filter = ('is_active', 'created_at')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('SMS Rate Configuration', {'fields': ('rate_per_sms', 'is_active')}),
        ('Recharge Limits', {'fields': ('minimum_recharge', 'maximum_recharge')}),
        ('Notes', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(SchoolSMSWallet)
class SchoolSMSWalletAdmin(admin.ModelAdmin):
    list_display = ('school', 'balance_amount', 'sms_balance', 'total_sms_sent', 'is_active', 'created_at')
    search_fields = ('school__name',)
    list_filter = ('is_active', 'created_at')
    readonly_fields = ('created_at', 'updated_at', 'total_recharged', 'total_sms_sent', 'total_sms_spent')
    fieldsets = (
        ('School & Wallet', {'fields': ('school', 'is_active')}),
        ('Current Balance', {'fields': ('balance_amount', 'sms_balance')}),
        ('Lifetime Statistics', {'fields': ('total_recharged', 'total_sms_sent', 'total_sms_spent'), 'classes': ('collapse',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(SMSTransaction)
class SMSTransactionAdmin(admin.ModelAdmin):
    list_display = ('school', 'amount', 'sms_credits', 'payment_method', 'status', 'created_at')
    search_fields = ('school__name', 'transaction_id', 'reference_code')
    list_filter = ('status', 'payment_method', 'created_at')
    readonly_fields = ('created_at', 'completed_at')
    fieldsets = (
        ('Transaction Info', {'fields': ('school', 'transaction_id', 'reference_code')}),
        ('Amount & Credits', {'fields': ('amount', 'sms_credits')}),
        ('Payment', {'fields': ('payment_method', 'status')}),
        ('Users', {'fields': ('requested_by', 'approved_by')}),
        ('Notes', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('created_at', 'completed_at'), 'classes': ('collapse',)}),
    )


@admin.register(SMSMessage)
class SMSMessageAdmin(admin.ModelAdmin):
    list_display = ('recipient_phone', 'recipient_name', 'recipient_type', 'status', 'sms_count', 'cost', 'created_at')
    search_fields = ('recipient_phone', 'recipient_name', 'message_text', 'batch_id')
    list_filter = ('status', 'recipient_type', 'created_at')
    readonly_fields = ('created_at', 'sent_at', 'delivered_at')
    fieldsets = (
        ('Message Content', {'fields': ('message_text', 'subject')}),
        ('Recipients', {'fields': ('school', 'recipient_type', 'recipient_phone', 'recipient_name')}),
        ('Targeting', {'fields': ('target_class', 'target_department', 'target_group', 'batch_id')}),
        ('Sending Details', {'fields': ('sent_by', 'status')}),
        ('Cost', {'fields': ('sms_count', 'cost')}),
        ('Provider Info', {'fields': ('provider_message_id', 'provider_status', 'error_message'), 'classes': ('collapse',)}),
        ('Timestamps', {'fields': ('created_at', 'sent_at', 'delivered_at'), 'classes': ('collapse',)}),
    )


@admin.register(SMSTemplate)
class SMSTemplateAdmin(admin.ModelAdmin):
    list_display = ('name', 'school', 'category', 'is_active', 'created_at')
    search_fields = ('name', 'school__name', 'template_text')
    list_filter = ('category', 'is_active', 'created_at')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Template Info', {'fields': ('school', 'name', 'category')}),
        ('Description', {'fields': ('description',)}),
        ('Template Text', {'fields': ('template_text',)}),
        ('Status', {'fields': ('is_active',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )
