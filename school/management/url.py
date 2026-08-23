from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect

# Import your existing views
from core import views as core_views

urlpatterns = [
    # Redirect any admin routes to the custom admin UI to prevent Django admin access
    path('supperadmin/', lambda request: redirect('/admins/')),
    
    # ========== FINANCE APP - ADD THIS LINE ==========
    path('finance/', include('finance.urls')),  # <-- THIS IS WHAT YOU NEED
    
    # Your existing URLs
    path('', core_views.login_view, name='login'),
    path('admins/', core_views.dashboard, name='dashboard'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('module/<str:module>/', core_views.load_module, name='load_module'),
    path('accounts/', core_views.accounts_dashboard, name='accounts_dashboard'),
    path('accounts/student-balances/', core_views.student_balances, name='student_balances'),
    path('accounts/student-instructor_list/<int:student_id>/', core_views.student_detail, name='student_detail'),
    path('accounts/create-invoice/', core_views.create_invoice, name='create_invoice'),
    path('accounts/invoices/', core_views.invoice_list, name='invoice_list'),
    path('accounts/report-payment/', core_views.record_payment, name='record_payment'),
    path('accounts/payment-history/', core_views.payment_history, name='payment_history'),
    path('accounts/report-expense/', core_views.record_expense, name='record_expense'),
    path('accounts/expenses/', core_views.expense_list, name='expense_list'),
    path('accounts/financial-report/', core_views.financial_report, name='financial_report'),
    path('admin/users/', core_views.user_management, name='user_management'),
    path('admin/users/<int:user_id>/delete/', core_views.delete_user_confirmation, name='delete_user_confirmation'),
]
from django.urls import path, include

urlpatterns = [
    path('supperadmin/', lambda request: redirect('/admins/')),
    path('accounts/', include('accounts.urls')),
    # Add this line below:
    path('finance/', include('finance.urls')), 
]
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect

# Import your existing views
from core import views as core_views

urlpatterns = [
    # Admin
    path('supperadmin/', admin.site.urls),
    
    # Payment Gateway URLs - ADD THIS!
    path('payments/', include('payments.urls')),  # ← ADD THIS LINE
    
    # Finance App
    path('finance/', include('finance.urls')),
    
    # Your existing URLs
    path('', core_views.login_view, name='login'),
    path('dashboard/', core_views.dashboard, name='dashboard'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    # ... rest of your existing URLs
]