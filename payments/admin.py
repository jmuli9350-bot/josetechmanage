from django.contrib import admin
from .models import PaymentTransaction, MpesaPayment, SwiftWalletPayment


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ('id', 'school', 'student', 'invoice', 'amount', 'status', 'transaction_id', 'created_at')
    list_filter = ('status', 'school')
    search_fields = ('transaction_id', 'reference', 'student__username', 'invoice__invoice_number')


@admin.register(MpesaPayment)
class MpesaPaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'student', 'amount', 'status', 'checkout_request_id', 'transaction_date')
    search_fields = ('checkout_request_id', 'mpesa_receipt_number', 'student__username')


@admin.register(SwiftWalletPayment)
class SwiftWalletPaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'student', 'amount', 'status', 'transaction_id', 'transaction_date')
    search_fields = ('transaction_id', 'reference', 'student__username')
