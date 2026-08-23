from django.contrib import admin
from .models import School, User
from school.models import SMSProvider, SMSRate, SMSTransaction, SMSMessage

# Site Admin - School Management
@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'phone', 'created_at')
    search_fields = ('name', 'email')
    readonly_fields = ('created_at',)
    fieldsets = (
        ('School Info', {'fields': ('name', 'subdomain')}),
        ('Contact Details', {'fields': ('email', 'phone', 'address')}),
        ('Timestamps', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('username', 'email', 'school', 'date_joined')
    list_filter = ('school', 'date_joined')
    search_fields = ('username', 'email', 'school__name')
    fieldsets = (
        ('User Info', {'fields': ('username', 'email')}),
        ('School', {'fields': ('school',)}),
        ('Important Dates', {'fields': ('date_joined',)}),
    )


# ==================== SITE-WIDE SMS MANAGEMENT ====================

@admin.register(SMSProvider)
class SiteAdminSMSProviderAdmin(admin.ModelAdmin):
    list_display = ('provider_name', 'sender_id', 'is_active', 'created_at')
    list_filter = ('is_active', 'provider_name', 'created_at')
    search_fields = ('provider_name', 'sender_id')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('Provider Configuration', {'fields': ('provider_name', 'sender_id', 'is_active')}),
        ('API Details', {'fields': ('api_key', 'api_secret', 'base_url')}),
        ('Notes', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(SMSRate)
class SiteAdminSMSRateAdmin(admin.ModelAdmin):
    list_display = ('rate_per_sms', 'minimum_recharge', 'maximum_recharge', 'is_active')
    list_filter = ('is_active', 'created_at')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        ('SMS Pricing', {'fields': ('rate_per_sms', 'is_active')}),
        ('Recharge Restrictions', {'fields': ('minimum_recharge', 'maximum_recharge')}),
        ('Notes', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(SMSTransaction)
class SiteAdminSMSTransactionAdmin(admin.ModelAdmin):
    list_display = ('school', 'amount', 'sms_credits', 'payment_method', 'status', 'created_at')
    search_fields = ('school__name', 'transaction_id')
    list_filter = ('status', 'payment_method', 'created_at')
    readonly_fields = ('created_at', 'completed_at')
    fieldsets = (
        ('Transaction Details', {'fields': ('school', 'transaction_id', 'reference_code')}),
        ('Amount & Credits', {'fields': ('amount', 'sms_credits')}),
        ('Payment Method', {'fields': ('payment_method', 'status')}),
        ('Approvals', {'fields': ('requested_by', 'approved_by')}),
        ('Notes', {'fields': ('notes',)}),
        ('Timestamps', {'fields': ('created_at', 'completed_at'), 'classes': ('collapse',)}),
    )


@admin.register(SMSMessage)
class SiteAdminSMSMessageAdmin(admin.ModelAdmin):
    list_display = ('school', 'recipient_phone', 'recipient_type', 'status', 'sms_count', 'created_at')
    search_fields = ('school__name', 'recipient_phone', 'recipient_name')
    list_filter = ('status', 'recipient_type', 'created_at')
    readonly_fields = ('created_at', 'sent_at', 'delivered_at')
    fieldsets = (
        ('Message Info', {'fields': ('school', 'message_text')}),
        ('Recipient Details', {'fields': ('recipient_type', 'recipient_phone', 'recipient_name')}),
        ('Delivery Status', {'fields': ('status', 'sms_count')}),
        ('Provider Info', {'fields': ('provider_message_id', 'provider_status', 'error_message'), 'classes': ('collapse',)}),
        ('Timestamps', {'fields': ('created_at', 'sent_at', 'delivered_at'), 'classes': ('collapse',)}),
    )