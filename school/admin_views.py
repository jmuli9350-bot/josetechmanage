"""
Admin panel views for site management
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Count, Sum, Q
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone
from datetime import timedelta, datetime
from decimal import Decimal
from uuid import uuid4
from django.db import transaction
from school.models import User, School, Payment, Invoice, StudentBalance, SchoolSettings, PlatformSettings, Department, SchoolClass
from payments.models import PaymentTransaction


def is_site_admin(user):
    """Check if user is site admin"""
    return user.is_authenticated and user.role == 'site_admin'


@login_required
@user_passes_test(is_site_admin)
def admin_dashboard(request):
    """Main admin dashboard with statistics"""
    
    # Calculate statistics
    total_schools = School.objects.count()
    total_users = User.objects.filter(role__in=['school_admin', 'teacher', 'student', 'accounts_clerk']).count()
    active_schools = School.objects.filter(is_active=True).count()
    
    # Financial stats
    total_revenue = Payment.objects.aggregate(Sum('amount'))['amount__sum'] or 0
    pending_payments = Invoice.objects.filter(status='pending').count()
    total_invoices = Invoice.objects.count()
    
    # Payment data for chart
    payment_data_last_30_days = Payment.objects.filter(
        payment_date__gte=timezone.now() - timedelta(days=30)
    ).annotate(date=TruncDate('payment_date')).values('date').annotate(amount=Sum('amount')).order_by('date')
    
    # Recent activities
    recent_payments = Payment.objects.select_related('student').order_by('-payment_date')[:5]
    recent_users = User.objects.order_by('-date_joined')[:5]
    
    # User role distribution
    user_distribution = User.objects.values('role').annotate(count=Count('id'))
    
    context = {
        'total_schools': total_schools,
        'total_users': total_users,
        'active_schools': active_schools,
        'total_revenue': total_revenue,
        'pending_payments': pending_payments,
        'total_invoices': total_invoices,
        'recent_payments': recent_payments,
        'recent_users': recent_users,
        'user_distribution': user_distribution,
        'payment_data': payment_data_last_30_days,
    }
    
    return render(request, 'school/admin/dashboard.html', context)


@login_required
@user_passes_test(is_site_admin)
def manage_schools(request):
    """Manage schools in the system"""
    from django.db.models import Prefetch
    from school.models import Subscription
    
    # Prefetch latest subscriptions for each school
    latest_subscriptions = Subscription.objects.all().order_by('-end_date')
    
    schools = School.objects.prefetch_related(
        Prefetch('subscriptions', queryset=latest_subscriptions)
    ).all().order_by('-created_at')
    
    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter == 'active':
        schools = schools.filter(is_active=True)
    elif status_filter == 'inactive':
        schools = schools.filter(is_active=False)
    
    # Search by name, email, or address
    search_query = request.GET.get('search', '')
    if search_query:
        schools = schools.filter(
            Q(name__icontains=search_query) | 
            Q(email__icontains=search_query) |
            Q(address__icontains=search_query)
        )
    
    # Filter by address
    address_filter = request.GET.get('address', '')
    if address_filter:
        schools = schools.filter(address__icontains=address_filter)
    
    # Get the filtered count
    filtered_school_count = schools.count()
    
    context = {
        'schools': schools,
        'filtered_school_count': filtered_school_count,
        'status_filter': status_filter,
        'search_query': search_query,
        'address_filter': address_filter,
        'section': 'admin_schools',
    }
    
    return render(request, 'school/admin/manage_schools.html', context)


@login_required
@user_passes_test(is_site_admin)
def manage_users(request):
    """Manage all users in the system"""
    users = User.objects.all().order_by('-date_joined')
    
    # Filter by role
    role_filter = request.GET.get('role', '')
    if role_filter:
        users = users.filter(role=role_filter)
    
    # Search
    search_query = request.GET.get('search', '')
    if search_query:
        users = users.filter(
            Q(username__icontains=search_query) | 
            Q(email__icontains=search_query) |
            Q(first_name__icontains=search_query)
        )
    
    # Status filter
    status_filter = request.GET.get('status', '')
    if status_filter == 'active':
        users = users.filter(is_active=True)
    elif status_filter == 'inactive':
        users = users.filter(is_active=False)
    
    # Get the filtered count
    filtered_user_count = users.count()
    
    context = {
        'users': users,
        'filtered_user_count': filtered_user_count,
        'role_filter': role_filter,
        'status_filter': status_filter,
        'search_query': search_query,
        'role_choices': User.ROLE_CHOICES,
        'section': 'users',
    }
    
    return render(request, 'school/admin/manage_users.html', context)


@login_required
@user_passes_test(is_site_admin)
def manage_payments(request):
    """Manage payments and invoices"""
    invoices = Invoice.objects.all().select_related('student', 'created_by').order_by('-issue_date')
    
    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter:
        invoices = invoices.filter(status=status_filter)
    
    # Date range filter
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    
    if date_from:
        invoices = invoices.filter(issue_date__date__gte=date_from)
    if date_to:
        invoices = invoices.filter(issue_date__date__lte=date_to)
    
    # Search
    search_query = request.GET.get('search', '')
    if search_query:
        invoices = invoices.filter(
            Q(invoice_number__icontains=search_query) |
            Q(student__username__icontains=search_query)
        )
    
    # Statistics
    total_invoiced = invoices.aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    total_collected = invoices.aggregate(Sum('amount_paid'))['amount_paid__sum'] or 0
    pending_amount = total_invoiced - total_collected
    filtered_invoice_count = invoices.count()
    
    context = {
        'invoices': invoices,
        'status_filter': status_filter,
        'search_query': search_query,
        'date_from': date_from,
        'date_to': date_to,
        'total_invoiced': total_invoiced,
        'total_collected': total_collected,
        'pending_amount': pending_amount,
        'filtered_invoice_count': filtered_invoice_count,
        'status_choices': Invoice.STATUS_CHOICES,
    }
    
    return render(request, 'school/admin/manage_payments.html', context)


@login_required
@user_passes_test(is_site_admin)
def system_settings(request):
    """System-wide settings"""
    settings = PlatformSettings.get_current()
    
    if request.method == 'POST':
        if not settings:
            settings = SchoolSettings()
        
        settings.footer_text = request.POST.get('footer_text', settings.footer_text)
        settings.support_phone = request.POST.get('school_phone', settings.support_phone)
        settings.support_whatsapp = request.POST.get('support_whatsapp', settings.support_whatsapp)
        settings.support_email = request.POST.get('school_email', settings.support_email)
        
        settings.save()
        return redirect('admin_settings')
    
    context = {
        'settings': settings or SchoolSettings(),
    }
    
    return render(request, 'school/admin/settings.html', context)


@login_required
@user_passes_test(is_site_admin)
def admin_reports(request):
    """Generate and view various reports"""
    
    # User statistics
    user_stats = {
        'total': User.objects.count(),
        'admins': User.objects.filter(role='site_admin').count(),
        'teachers': User.objects.filter(role='teacher').count(),
        'students': User.objects.filter(role='student').count(),
        'staff': User.objects.filter(role='accounts_clerk').count(),
    }
    
    # Financial statistics
    total_revenue = Payment.objects.aggregate(Sum('amount'))['amount__sum'] or 0
    total_invoiced = Invoice.objects.aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    total_collected = Invoice.objects.aggregate(Sum('amount_paid'))['amount_paid__sum'] or 0
    finance_stats = {
        'total_revenue': total_revenue,
        'total_invoiced': total_invoiced,
        'total_collected': total_collected,
        'pending_payments': Invoice.objects.filter(status__in=['pending', 'partial']).count(),
        'collection_rate': (total_collected / total_invoiced * 100) if total_invoiced > 0 else 0,
    }
    
    # School statistics
    school_stats = {
        'total': School.objects.count(),
        'active': School.objects.filter(is_active=True).count(),
        'inactive': School.objects.filter(is_active=False).count(),
    }
    
    # Monthly revenue
    monthly_revenue = Payment.objects.annotate(
        month=TruncMonth('payment_date')
    ).values('month').annotate(amount=Sum('amount')).order_by('month')
    
    context = {
        'user_stats': user_stats,
        'finance_stats': finance_stats,
        'school_stats': school_stats,
        'monthly_revenue': monthly_revenue,
    }
    
    return render(request, 'school/admin/reports.html', context)


@login_required
@user_passes_test(is_site_admin)
def admin_view_user(request, user_id):
    """View and edit a user within the site-admin panel (keeps admin sidebar).

    Supports GET (HTML) and POST (form submission or AJAX JSON).
    """
    user_to_view = get_object_or_404(User, id=user_id)

    # If this is an AJAX/JSON GET, return JSON similar to the existing view_user
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json'
    if request.method == 'GET' and is_ajax:
        data = {
            'id': user_to_view.id,
            'first_name': user_to_view.first_name,
            'last_name': user_to_view.last_name,
            'email': user_to_view.email,
            'username': user_to_view.username,
            'role': user_to_view.role,
            'phone': getattr(user_to_view, 'phone', ''),
            'class_name': getattr(user_to_view, 'class_name', ''),
            'admission_number': getattr(user_to_view, 'admission_number', ''),
            'teacher_subjects': getattr(user_to_view, 'teacher_subjects', ''),
            'is_class_teacher': getattr(user_to_view, 'is_class_teacher', False),
            'class_teacher_of': getattr(user_to_view, 'class_teacher_of', ''),
            'class_teacher_stream': getattr(user_to_view, 'class_teacher_stream', ''),
            'is_active': user_to_view.is_active,
            'date_joined': user_to_view.date_joined.isoformat() if user_to_view.date_joined else None,
        }
        return JsonResponse({'status': 'ok', 'user': data, 'role_choices': User.ROLE_CHOICES})

    # Handle POST edits (site-admin may edit any user)
    if request.method == 'POST':
        is_admin = True  # by decorator guarantee
        try:
            user_to_view.first_name = request.POST.get('first_name', user_to_view.first_name).strip()
            user_to_view.last_name = request.POST.get('last_name', user_to_view.last_name).strip()
            user_to_view.email = request.POST.get('email', user_to_view.email).strip() or None
            user_to_view.username = request.POST.get('username', user_to_view.username).strip()

            # role and is_active can be changed by site_admin
            new_role = request.POST.get('role')
            if new_role in [r[0] for r in User.ROLE_CHOICES]:
                user_to_view.role = new_role
            user_to_view.is_active = request.POST.get('is_active') == 'on'

            user_to_view.phone = request.POST.get('phone', user_to_view.phone) or None
            user_to_view.class_name = request.POST.get('class_name', user_to_view.class_name) or None
            user_to_view.admission_number = request.POST.get('admission_number', user_to_view.admission_number) or None
            user_to_view.birth_certificate_number = request.POST.get('birth_certificate_number', user_to_view.birth_certificate_number) or None

            dob_str = request.POST.get('date_of_birth', '').strip()
            if dob_str:
                try:
                    user_to_view.date_of_birth = datetime.strptime(dob_str, '%Y-%m-%d').date()
                except Exception:
                    user_to_view.date_of_birth = None
            else:
                user_to_view.date_of_birth = None

            user_to_view.parent_name = request.POST.get('parent_name', user_to_view.parent_name) or ''
            user_to_view.parent_phone = request.POST.get('parent_phone', user_to_view.parent_phone) or ''
            user_to_view.parent_email = request.POST.get('parent_email', user_to_view.parent_email) or ''

            user_to_view.teacher_subjects = request.POST.get('teacher_subjects', user_to_view.teacher_subjects) or ''
            user_to_view.is_class_teacher = request.POST.get('is_class_teacher') == 'on'
            user_to_view.class_teacher_of = request.POST.get('class_teacher_of', user_to_view.class_teacher_of) or ''
            user_to_view.class_teacher_stream = request.POST.get('class_teacher_stream', user_to_view.class_teacher_stream) or ''

            new_password = request.POST.get('password', '').strip()
            if new_password:
                user_to_view.set_password(new_password)

            user_to_view.full_clean()
            user_to_view.save()

            if is_ajax:
                return JsonResponse({'status': 'ok', 'message': 'User updated successfully.'})
            messages.success(request, 'User updated successfully.')
            return redirect('admin_view_user', user_id=user_to_view.id)
        except Exception as e:
            if is_ajax:
                return JsonResponse({'status': 'error', 'errors': {'error': str(e)}}, status=400)
            messages.error(request, f'Error: {e}')

    # For GET (HTML) render admin-specific template
    balance = None
    invoices = None
    payments = None

    if user_to_view.role == 'student':
        balance = StudentBalance.objects.get_or_create(student=user_to_view)[0]
        invoices = user_to_view.invoices.all().order_by('-issue_date')
        payments = user_to_view.payments.all().order_by('-payment_date')

    total_invoices = invoices.aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0') if invoices is not None else Decimal('0')
    total_paid = payments.aggregate(Sum('amount'))['amount__sum'] or Decimal('0') if payments is not None else Decimal('0')
    computed_due = total_invoices - total_paid

    context = {
        'student': user_to_view,
        'balance': balance,
        'invoices': invoices,
        'payments': payments,
        'user_role': user_to_view.role,
        'current_user_role': request.user.role,
        'total_invoices': total_invoices,
        'total_paid': total_paid,
        'computed_due': computed_due,
        'role_choices': User.ROLE_CHOICES,
        'section': 'users',
    }
    return render(request, 'school/admin/user_detail.html', context)


@login_required
@user_passes_test(is_site_admin)
def admin_edit_user(request, user_id):
    """Alias to the admin view which accepts POST edits; keep URL semantics."""
    return admin_view_user(request, user_id)


@login_required
@user_passes_test(is_site_admin)
def admin_delete_user(request, user_id):
    """Delete a user from the site-admin panel."""
    if request.method != 'POST':
        return redirect('admin_manage_users')

    user_to_delete = get_object_or_404(User, id=user_id)
    if user_to_delete.id == request.user.id:
        messages.error(request, 'You cannot delete your own account.')
        return redirect('admin_manage_users')

    protected_roles = ['site_admin', 'school_admin', 'accounts_clerk', 'hod_academics', 'hod_sports', 'hod_counselling']
    if user_to_delete.is_superuser or user_to_delete.role in protected_roles:
        messages.error(request, 'This account type cannot be deleted from the site admin panel.')
        return redirect('admin_manage_users')

    try:
        from school.views import purge_user_related_data
        if user_to_delete.role != 'teacher':
            purge_user_related_data(user_to_delete)
        user_to_delete.delete()
        messages.success(request, f'User {user_to_delete.get_full_name() or user_to_delete.username} was deleted successfully.')
    except Exception as exc:
        messages.error(request, f'Unable to delete this user: {exc}')

    return redirect('admin_manage_users')


@login_required
@user_passes_test(is_site_admin)
def admin_suspend_user(request, user_id):
    """Suspend a user (site-admin only). Expects POST."""
    if request.method != 'POST':
        return redirect('admin_manage_users')
    user_to_suspend = User.objects.filter(id=user_id).first()
    if not user_to_suspend:
        return redirect('admin_manage_users')
    # Prevent suspending superusers or self
    if user_to_suspend.is_superuser or user_to_suspend.id == request.user.id:
        return redirect('admin_manage_users')
    if user_to_suspend.is_active:
        user_to_suspend.is_active = False
        user_to_suspend.save()
    return redirect('admin_manage_users')


@login_required
@user_passes_test(is_site_admin)
def admin_unsuspend_user(request, user_id):
    """Activate a suspended user (site-admin only). Expects POST."""
    if request.method != 'POST':
        return redirect('admin_manage_users')
    user_to_activate = User.objects.filter(id=user_id).first()
    if not user_to_activate:
        return redirect('admin_manage_users')
    if user_to_activate.is_superuser:
        return redirect('admin_manage_users')
    if not user_to_activate.is_active:
        user_to_activate.is_active = True
        user_to_activate.save()
    return redirect('admin_manage_users')


# ==================== SMS MANAGEMENT VIEWS (SITE ADMIN) ====================

@login_required
@user_passes_test(is_site_admin)
def sms_management_dashboard(request):
    """SMS Management Dashboard for Site Admin"""
    from school.models import SMSProvider, SMSRate, SchoolSMSWallet, SMSTransaction, SMSMessage
    
    # SMS Statistics
    total_sms_sent = SMSMessage.objects.filter(status__in=['sent', 'delivered']).count()
    total_sms_failed = SMSMessage.objects.filter(status='failed').count()
    total_sms_revenue = SMSTransaction.objects.filter(status='completed').aggregate(Sum('amount'))['amount__sum'] or Decimal('0')
    pending_recharges = SMSTransaction.objects.filter(status='pending').count()
    
    # Active provider
    active_provider = SMSProvider.objects.filter(is_active=True).first()
    
    # Current rate
    current_rate = SMSRate.objects.filter(is_active=True).first()
    
    # Top schools by SMS usage
    top_schools = School.objects.annotate(
        sms_count=Count('sms_messages')
    ).order_by('-sms_count')[:5]
    
    # SMS data for chart (last 30 days)
    sms_daily_data = SMSMessage.objects.filter(
        created_at__gte=timezone.now() - timedelta(days=30),
        status__in=['sent', 'delivered']
    ).annotate(date=TruncDate('created_at')).values('date').annotate(count=Count('id')).order_by('date')
    
    # Recent transactions
    recent_transactions = SMSTransaction.objects.select_related('school').order_by('-created_at')[:10]
    
    context = {
        'total_sms_sent': total_sms_sent,
        'total_sms_failed': total_sms_failed,
        'total_sms_revenue': total_sms_revenue,
        'pending_recharges': pending_recharges,
        'active_provider': active_provider,
        'current_rate': current_rate,
        'top_schools': top_schools,
        'sms_daily_data': list(sms_daily_data),
        'recent_transactions': recent_transactions,
        'section': 'sms',
    }
    return render(request, 'school/admin/sms_dashboard.html', context)


@login_required
@user_passes_test(is_site_admin)
def configure_sms_provider(request):
    """Configure SMS Provider"""
    from school.forms import SMSProviderForm
    from school.models import SMSProvider
    
    # Get existing provider or create new
    provider = SMSProvider.objects.first()
    
    if request.method == 'POST':
        form = SMSProviderForm(request.POST, instance=provider)
        if form.is_valid():
            form.save()
            messages.success(request, 'SMS Provider configured successfully!')
            return redirect('superadmin_sms_hub')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = SMSProviderForm(instance=provider)
    
    context = {
        'form': form,
        'provider': provider,
        'section': 'sms',
        'page': 'provider',
    }
    return render(request, 'school/admin/sms_provider_config.html', context)


@login_required
@user_passes_test(is_site_admin)
def manage_sms_rate(request):
    """Manage SMS Rate"""
    from school.forms import SMSRateForm
    from school.models import SMSRate
    
    # Get current rate or create new
    rate = SMSRate.objects.filter(is_active=True).first()
    
    if request.method == 'POST':
        form = SMSRateForm(request.POST, instance=rate)
        if form.is_valid():
            # If editing existing rate, create new version instead
            if rate and request.POST.get('create_new') == 'on':
                form.instance.pk = None
                rate.is_active = False
                rate.save()
            
            form.save()
            messages.success(request, 'SMS Rate updated successfully!')
            return redirect('superadmin_sms_hub')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = SMSRateForm(instance=rate)
    
    # Get rate history
    rate_history = SMSRate.objects.all().order_by('-created_at')
    
    context = {
        'form': form,
        'rate': rate,
        'rate_history': rate_history,
        'section': 'sms',
        'page': 'rate',
    }
    return render(request, 'school/admin/sms_rate_management.html', context)


@login_required
@user_passes_test(is_site_admin)
def schools_sms_recharge(request):
    """Credit a school's SMS wallet directly from the site admin hub."""
    from school.forms import AdminSMSWalletRechargeForm
    from school.models import SMSRate, SMSTransaction, SchoolSMSWallet

    form = AdminSMSWalletRechargeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        school = form.cleaned_data['school']
        amount = form.cleaned_data['amount']
        rate = SMSRate.objects.filter(is_active=True).first()
        sms_credits = int(amount / rate.rate_per_sms) if rate and rate.rate_per_sms > 0 else 0

        if sms_credits <= 0:
            form.add_error('amount', 'The current SMS rate produces no SMS credits for this amount.')
        else:
            with transaction.atomic():
                SchoolSMSWallet.objects.get_or_create(school=school)
                recharge = SMSTransaction.objects.create(
                    school=school,
                    amount=amount,
                    sms_credits=sms_credits,
                    rate_per_sms=rate.rate_per_sms,
                    payment_method='manual',
                    status='pending',
                    transaction_id=f'ADMIN-{uuid4().hex[:24].upper()}',
                    requested_by=request.user,
                    notes=form.cleaned_data['notes'],
                )
                completed = recharge.mark_completed(admin_user=request.user)
            if completed:
                messages.success(request, f'KES {amount} added to {school.name} SMS wallet ({sms_credits} SMS credits).')
                return redirect('superadmin_sms_school_recharge')
            recharge.delete()
            form.add_error(None, 'The provider balance could not be verified or does not have enough SMS credits.')

    context = {
        'form': form,
        'section': 'sms',
        'page': 'school-recharge',
    }
    return render(request, 'school/admin/sms_school_recharge.html', context)


@login_required
@user_passes_test(is_site_admin)
def sms_self_recharge(request):
    """Start a BrightPay STK push to fund the site-admin provider wallet."""
    from school.forms import AdminSMSProviderRechargeForm
    from school.models import SMSProvider
    from payments.models import PaymentTransaction
    from payments.brightpay_service import BrightPayService

    provider = SMSProvider.get_active_provider()
    form = AdminSMSProviderRechargeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if not provider:
            form.add_error(None, 'Configure an active SMS provider before topping up the wallet.')
        else:
            try:
                brightpay = BrightPayService()
                reference = f'SMSRECHARGE:{provider.id}:{uuid4().hex[:12].upper()}'
                response = brightpay.initiate_payment(
                    phone_number=form.cleaned_data['phone_number'],
                    amount=form.cleaned_data['amount'],
                    reference=reference,
                )
                checkout_id = response.get('checkout_id') or response.get('checkoutId') or response.get('transaction_id')
                if response.get('success', True) and checkout_id:
                    PaymentTransaction.objects.create(
                        student=request.user,
                        amount=form.cleaned_data['amount'],
                        phone=form.cleaned_data['phone_number'],
                        reference=reference,
                        transaction_id=checkout_id,
                        status='PENDING',
                    )
                    messages.success(request, 'BrightPay STK Push sent. Enter your PIN to complete the wallet top-up.')
                    return redirect(f'/superadmin/sms/selfrecharge/?checkout_id={checkout_id}')
                form.add_error(None, response.get('message', 'BrightPay could not start the wallet top-up.'))
            except Exception as exc:
                form.add_error(None, f'Unable to start BrightPay payment: {exc}')

    context = {
        'form': form,
        'provider': provider,
        'section': 'sms',
        'page': 'self-recharge',
        'checkout_id': request.GET.get('checkout_id', ''),
    }
    return render(request, 'school/admin/sms_self_recharge.html', context)


@login_required
@user_passes_test(is_site_admin)
def sms_wallet_recharge_requests(request):
    """View and approve SMS wallet recharge requests"""
    from school.models import SMSTransaction
    from school.forms import SMSTransactionApprovalForm
    
    # Filter by status
    status_filter = request.GET.get('status', 'pending')
    
    if status_filter:
        transactions = SMSTransaction.objects.filter(status=status_filter)
    else:
        transactions = SMSTransaction.objects.all()
    
    transactions = transactions.select_related('school', 'requested_by').order_by('-created_at')
    
    # Paginate
    from django.core.paginator import Paginator
    paginator = Paginator(transactions, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'status_filter': status_filter,
        'section': 'sms',
        'page': 'recharges',
    }
    return render(request, 'school/admin/sms_recharge_requests.html', context)


@login_required
@user_passes_test(is_site_admin)
def approve_sms_recharge(request, transaction_id):
    """Approve SMS wallet recharge"""
    from school.models import SMSTransaction
    from school.forms import SMSTransactionApprovalForm
    
    transaction = get_object_or_404(SMSTransaction, id=transaction_id)
    
    if request.method == 'POST':
        form = SMSTransactionApprovalForm(request.POST, instance=transaction)
        if form.is_valid():
            status = form.cleaned_data['status']
            
            if status == 'completed':
                if transaction.mark_completed(admin_user=request.user):
                    messages.success(request, f'SMS wallet recharge of KES {transaction.amount} approved for {transaction.school.name}!')
                else:
                    messages.error(request, 'The provider balance could not be verified or does not have enough SMS credits.')
            elif status == 'failed':
                transaction.status = 'failed'
                transaction.save()
                messages.warning(request, 'Recharge marked as failed.')
            elif status == 'cancelled':
                transaction.status = 'cancelled'
                transaction.save()
                messages.info(request, 'Recharge cancelled.')
            
            return redirect('sms_wallet_recharge_requests')
    else:
        form = SMSTransactionApprovalForm(instance=transaction)
    
    context = {
        'form': form,
        'transaction': transaction,
        'section': 'sms',
    }
    return render(request, 'school/admin/sms_approve_recharge.html', context)


@login_required
@user_passes_test(is_site_admin)
def sms_usage_reports(request):
    """SMS Usage Reports and Analytics"""
    from school.models import SMSMessage, SMSTransaction, SchoolSMSWallet
    
    # Date range filter
    days = request.GET.get('days', '30')
    try:
        days = int(days)
    except:
        days = 30
    
    start_date = timezone.now() - timedelta(days=days)
    
    # Overall statistics
    total_sms_sent = SMSMessage.objects.filter(
        created_at__gte=start_date,
        status__in=['sent', 'delivered']
    ).count()
    
    total_sms_revenue = SMSTransaction.objects.filter(
        status='completed',
        completed_at__gte=start_date
    ).aggregate(Sum('amount'))['amount__sum'] or Decimal('0')
    
    # Per-school breakdown
    school_stats = []
    for school in School.objects.filter(is_active=True):
        wallet = SchoolSMSWallet.objects.filter(school=school).first()
        sms_sent = SMSMessage.objects.filter(
            school=school,
            status__in=['sent', 'delivered'],
            created_at__gte=start_date
        ).count()
        total_spent = SMSTransaction.objects.filter(
            school=school,
            status='completed',
            completed_at__gte=start_date
        ).aggregate(Sum('amount'))['amount__sum'] or Decimal('0')
        
        if wallet or sms_sent > 0 or total_spent > 0:
            school_stats.append({
                'school': school,
                'wallet_balance': wallet.balance_amount if wallet else 0,
                'sms_balance': wallet.sms_balance if wallet else 0,
                'sms_sent': sms_sent,
                'total_spent': total_spent,
                'efficiency': round(sms_sent / float(total_spent), 2) if total_spent else 0,
            })
    
    # SMS trends
    sms_trends = SMSMessage.objects.filter(
        created_at__gte=start_date,
        status__in=['sent', 'delivered']
    ).annotate(date=TruncDate('created_at')).values('date').annotate(
        count=Count('id'),
        cost=Sum('cost')
    ).order_by('date')

    avg_sms_per_school = round(total_sms_sent / len(school_stats)) if school_stats else 0
    
    context = {
        'days': days,
        'start_date': start_date,
        'total_sms_sent': total_sms_sent,
        'total_sms_revenue': total_sms_revenue,
        'school_stats': school_stats,
        'avg_sms_per_school': avg_sms_per_school,
        'sms_trends': list(sms_trends),
        'section': 'sms',
        'page': 'reports',
    }
    return render(request, 'school/admin/sms_reports.html', context)


@login_required
@user_passes_test(is_site_admin)
def admin_sms_hub(request):
    """Comprehensive SMS Management Hub for Site Admin - centralized SMS page"""
    from school.communication_service import CommunicationService
    from school.models import SMSProvider, SMSRate, SMSTransaction, SMSMessage, SchoolSMSWallet
    
    # SMS Statistics
    total_sms_sent = SMSMessage.objects.filter(status__in=['sent', 'delivered']).count()
    total_sms_failed = SMSMessage.objects.filter(status='failed').count()
    total_sms_pending = SMSMessage.objects.filter(status='pending').count()
    total_sms_revenue = SMSTransaction.objects.filter(status='completed').aggregate(Sum('amount'))['amount__sum'] or Decimal('0')
    
    # Wallet statistics
    total_wallets = SchoolSMSWallet.objects.filter(is_active=True).count()
    total_wallet_balance = SchoolSMSWallet.objects.filter(is_active=True).aggregate(Sum('balance_amount'))['balance_amount__sum'] or Decimal('0')
    total_wallet_sms = SchoolSMSWallet.objects.filter(is_active=True).aggregate(Sum('sms_balance'))['sms_balance__sum'] or 0
    
    # Transaction statistics
    pending_recharges = SMSTransaction.objects.filter(status='pending').count()
    completed_transactions = SMSTransaction.objects.filter(status='completed').count()
    failed_transactions = SMSTransaction.objects.filter(status='failed').count()
    
    # Active provider and rate
    active_provider = SMSProvider.objects.filter(is_active=True).first()
    current_rate = SMSRate.objects.filter(is_active=True).first()
    live_provider_balance = CommunicationService.get_africastalking_balance(active_provider)
    provider_balance_is_live = live_provider_balance is not None
    displayed_provider_balance = live_provider_balance if provider_balance_is_live else (
        active_provider.balance_amount if active_provider else Decimal('0')
    )
    displayed_sms_balance = (
        int(live_provider_balance)
        if provider_balance_is_live else (active_provider.sms_balance if active_provider else 0)
    )
    
    # Top schools by SMS usage
    top_schools = School.objects.annotate(
        sms_count=Count('sms_messages')
    ).filter(sms_count__gt=0).order_by('-sms_count')[:5]
    
    # Recent transactions
    recent_transactions = SMSTransaction.objects.select_related('school').order_by('-created_at')[:5]
    
    # Recent messages
    recent_messages = SMSMessage.objects.select_related('school').order_by('-created_at')[:5]
    
    # SMS trends (last 30 days)
    sms_daily_data = SMSMessage.objects.filter(
        created_at__gte=timezone.now() - timedelta(days=30),
        status__in=['sent', 'delivered']
    ).annotate(date=TruncDate('created_at')).values('date').annotate(count=Count('id')).order_by('date')
    
    context = {
        # Statistics
        'total_sms_sent': total_sms_sent,
        'total_sms_failed': total_sms_failed,
        'total_sms_pending': total_sms_pending,
        'total_sms_revenue': total_sms_revenue,
        
        # Wallet stats
        'total_wallets': total_wallets,
        'total_wallet_balance': total_wallet_balance,
        'total_wallet_sms': total_wallet_sms,
        
        # Transaction stats
        'pending_recharges': pending_recharges,
        'completed_transactions': completed_transactions,
        'failed_transactions': failed_transactions,
        
        # Configuration
        'active_provider': active_provider,
        'current_rate': current_rate,
        'displayed_provider_balance': displayed_provider_balance,
        'displayed_sms_balance': displayed_sms_balance,
        'provider_balance_is_live': provider_balance_is_live,
        
        # Data
        'top_schools': top_schools,
        'recent_transactions': recent_transactions,
        'recent_messages': recent_messages,
        'sms_daily_data': list(sms_daily_data),
        
        'section': 'sms',
        'page': 'hub',
    }
    return render(request, 'school/admin/sms_hub.html', context)
