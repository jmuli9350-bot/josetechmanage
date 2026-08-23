"""
School Admin SMS Management Views
Allows schools to manage their SMS wallets and send SMS messages
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.db.models import Count, Sum, Q, F
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.core.paginator import Paginator
from datetime import timedelta
from decimal import Decimal
import json
import uuid
from django.urls import reverse

from school.models import (
    User, School, SchoolSMSWallet, SMSTransaction, SMSMessage,
    SMSRate, SMSProvider, StudentMark, SchoolSettings, AttendanceRecord,
    StudentBalance
)
from school.forms import (
    SMSWalletRechargeForm, SendSMSForm, BulkSMSForm
)
from school.communication_service import CommunicationService


def is_school_admin(user):
    """Check if user is school admin"""
    return user.is_authenticated and user.role == 'school_admin' and user.school


@login_required
@user_passes_test(is_school_admin)
def sms_dashboard(request):
    """SMS Dashboard for School Admin"""
    school = request.user.school
    wallet = SchoolSMSWallet.objects.get_or_create(school=school)[0]
    
    # SMS Statistics
    total_sms_sent = SMSMessage.objects.filter(
        school=school,
        status__in=['sent', 'delivered']
    ).count()
    
    total_failed = SMSMessage.objects.filter(
        school=school,
        status='failed'
    ).count()
    
    # Today's SMS count
    today_sms = SMSMessage.objects.filter(
        school=school,
        created_at__date=timezone.now().date(),
        status__in=['sent', 'delivered']
    ).count()
    
    # Recent messages
    recent_messages = SMSMessage.objects.filter(school=school).order_by('-created_at')[:10]
    
    # Recent transactions
    recent_transactions = SMSTransaction.objects.filter(school=school).order_by('-created_at')[:5]

    return render(request, 'school/sms/dashboard.html', {
        'wallet': wallet,
        'total_sms_sent': total_sms_sent,
        'total_failed': total_failed,
        'today_sms': today_sms,
        'recent_messages': recent_messages,
        'recent_transactions': recent_transactions,
        'section': 'sms',
    })


@login_required
@user_passes_test(is_school_admin)
def sms_wallet(request):
    """Show the school's SMS wallet and recharge history."""
    school = request.user.school
    wallet = SchoolSMSWallet.objects.get_or_create(school=school)[0]
    transactions = SMSTransaction.objects.filter(school=school).order_by('-created_at')
    return render(request, 'school/sms/wallet.html', {
        'wallet': wallet,
        'transactions': transactions,
        'section': 'sms',
        'page': 'wallet',
    })


@login_required
@user_passes_test(is_school_admin)
def recharge_sms_wallet(request):
    """Submit a manual SMS wallet recharge request for admin approval."""
    school = request.user.school
    form = SMSWalletRechargeForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        amount = form.cleaned_data['amount']
        rate = SMSRate.objects.filter(is_active=True).first()
        sms_credits = int(amount / rate.rate_per_sms) if rate and rate.rate_per_sms > 0 else 0
        transaction = SMSTransaction.objects.create(
            school=school,
            amount=amount,
            sms_credits=sms_credits,
            payment_method=form.cleaned_data['payment_method'],
            reference_code=form.cleaned_data['reference_code'],
            requested_by=request.user,
            notes=f"Payment phone: {form.cleaned_data['phone_number']}. {form.cleaned_data['notes']}".strip(),
            status='pending',
        )
        return redirect(
            f"{reverse('admin_sms_hub')}?recharge_status=pending&"
            f"transaction_id={transaction.transaction_id}&transaction_pk={transaction.id}"
        )

    return render(request, 'school/sms/recharge.html', {
        'form': form,
        'section': 'sms',
        'page': 'wallet',
    })


@login_required
@user_passes_test(is_school_admin)
def send_sms(request):
    """Send SMS Message"""
    school = request.user.school
    wallet = SchoolSMSWallet.objects.get_or_create(school=school)[0]
    provider = SMSProvider.get_active_provider()

    sender_name = (school.sms_sender_name or 'JOSETECH_APP').strip() or 'JOSETECH_APP'
    school_label = (school.sms_school_name or school.name or 'ABC SCHOOL').strip() or 'ABC SCHOOL'
    result_note = (school.sms_result_note or 'PLEASE REVISE WITH YOUR LEARNER').strip() or 'PLEASE REVISE WITH YOUR LEARNER'
    reply_notice = (school.sms_reply_notice or 'THIS SENDER DOES NOT SUPPORT REPLIES').strip() or 'THIS SENDER DOES NOT SUPPORT REPLIES'
    preset_options = {
        'results': {
            'label': 'Results to Students/Parents',
            'message': (
                f'{sender_name}\n'
                f'{school_label}\n'
                'SUBJECTS\n'
                'Dear {{student_name}}, your academic results are now available.\n'
                f'{result_note}\n'
                f'{reply_notice}'
            ),
            'audience_map': {'students': 'all_students', 'parents': 'all_parents', 'both': 'all_students'}
        },
        'fee_reminder': {
            'label': 'Fee Reminder to Students/Parents',
            'message': 'Dear parent/student, this is to inform you of the current fee status for the student. Kindly review the outstanding balance and settle it promptly.',
            'audience_map': {'students': 'all_students', 'parents': 'all_parents', 'both': 'all_parents'}
        },
        'attendance': {
            'label': 'Attendance Update to Students/Parents',
            'message': 'Dear parent/student, this is to inform you of the current attendance status for the student. Kindly review the updates.',
            'audience_map': {'students': 'all_students', 'parents': 'all_parents', 'both': 'all_parents'}
        },
        'meeting': {
            'label': 'Meeting Notice',
            'message': 'Dear stakeholder, a school meeting has been scheduled. Please attend on the stated date and time as communicated by the school.',
            'audience_map': {'teachers': 'all_teachers', 'parents': 'all_parents', 'students': 'all_students', 'other': 'single'}
        },
        'other': {
            'label': 'Other Message',
            'message': '',
            'audience_map': {'custom': 'single'}
        },
    }

    # Check if wallet has balance
    if wallet.sms_balance <= 0:
        messages.warning(request, 'Your SMS wallet has no balance. Please recharge first.')
        return redirect('recharge_sms_wallet')

    preset_choice = request.GET.get('preset', '').strip().lower()
    audience_choice = request.GET.get('audience', '').strip().lower()
    students_param = request.GET.get('students', '').strip()
    preset_selection = None
    initial_form_data = {}

    if preset_choice in preset_options:
        preset_selection = preset_options[preset_choice]
        allowed_targets = preset_selection['audience_map']
        target_key = audience_choice if audience_choice in allowed_targets else next(iter(allowed_targets))
        recipient_type = allowed_targets[target_key]
        initial_form_data['recipient_type_display'] = recipient_type
        if preset_selection['message']:
            initial_form_data['message_text'] = preset_selection['message']
        preset_selection['selected_audience'] = target_key

    # If students are passed via the hub (comma separated ids), pass them to the send page
    selected_students = None
    if students_param:
        ids = [s for s in students_param.split(',') if s.strip().isdigit()]
        if ids:
            selected_students = ids
            # default recipient type when specific students selected: send to their parents
            initial_form_data['recipient_type_display'] = 'all_parents'

    if request.method == 'POST':
        if not provider:
            messages.error(request, 'SMS sending is unavailable because no SMS provider is configured.')
            return redirect('admin_sms_hub')
        form = SendSMSForm(school=school, data=request.POST)
        if form.is_valid():
            recipient_type = form.cleaned_data['recipient_type_display']
            message_text = form.cleaned_data['message_text']
            subject = form.cleaned_data.get('subject', '')

            recipients = []
            recipient_count = 0

            try:
                # If the POST contains a selected_students hidden field (from hub), use those
                post_selected = request.POST.get('selected_students', '').strip()
                if post_selected:
                    ids = [int(s) for s in post_selected.split(',') if s.strip().isdigit()]
                    students_qs = User.objects.filter(pk__in=ids, school=school, role='student')
                    for student in students_qs:
                        if student.parent_phone:
                            recipients.append({
                                'phone': student.parent_phone,
                                'name': student.parent_name or student.first_name,
                                'type': 'parent',
                                'student': student
                            })
                    recipient_count = len(recipients)
                else:
                    # Get recipients based on type
                    if recipient_type == 'single':
                        phone = form.cleaned_data['single_phone']
                        recipients = [{'phone': phone, 'name': 'Contact', 'type': 'custom'}]
                        recipient_count = 1

                    elif recipient_type == 'class':
                        class_name = form.cleaned_data['class_name']
                        students = User.objects.filter(
                            school=school,
                            role='student',
                            class_name__iexact=class_name
                        )
                        for student in students:
                            if student.parent_phone:
                                recipients.append({
                                    'phone': student.parent_phone,
                                    'name': student.parent_name or student.first_name,
                                    'type': 'parent',
                                    'student': student
                                })
                        recipient_count = len(recipients)

                    elif recipient_type == 'department':
                        department = form.cleaned_data['department']
                        teachers = User.objects.filter(
                            school=school,
                            role__in=['teacher', 'hod_academics'],
                            department__iexact=department
                        )
                        for teacher in teachers:
                            teacher_phone = getattr(teacher, 'phone_number', '') or getattr(teacher, 'phone', '')
                            if teacher_phone:
                                recipients.append({
                                    'phone': teacher_phone,
                                    'name': teacher.get_full_name() or teacher.username,
                                    'type': 'teacher',
                                    'user': teacher
                                })
                        recipient_count = len(recipients)

                    elif recipient_type == 'all_students':
                        students = User.objects.filter(
                            school=school,
                            role='student'
                        )
                        for student in students:
                            if student.parent_phone:
                                recipients.append({
                                    'phone': student.parent_phone,
                                    'name': student.parent_name or student.first_name,
                                    'type': 'parent',
                                    'student': student
                                })
                        recipient_count = len(recipients)

                    elif recipient_type == 'all_teachers':
                        teachers = User.objects.filter(
                            school=school,
                            role__in=['teacher', 'hod_academics', 'hod_sports', 'hod_counselling']
                        )
                        for teacher in teachers:
                            teacher_phone = getattr(teacher, 'phone_number', '') or getattr(teacher, 'phone', '')
                            if teacher_phone:
                                recipients.append({
                                    'phone': teacher_phone,
                                    'name': teacher.get_full_name() or teacher.username,
                                    'type': 'teacher',
                                    'user': teacher
                                })
                        recipient_count = len(recipients)

                    elif recipient_type == 'all_parents':
                        students = User.objects.filter(
                            school=school,
                            role='student'
                        ).exclude(parent_phone='')
                        for student in students:
                            if student.parent_phone:
                                recipients.append({
                                    'phone': student.parent_phone,
                                    'name': student.parent_name or student.first_name,
                                    'type': 'parent',
                                    'student': student
                                })
                        recipient_count = len(recipients)

                    elif recipient_type == 'parents_of_class':
                        class_name = form.cleaned_data['class_name']
                        students = User.objects.filter(
                            school=school,
                            role='student',
                            class_name__iexact=class_name
                        ).exclude(parent_phone='')
                        for student in students:
                            if student.parent_phone:
                                recipients.append({
                                    'phone': student.parent_phone,
                                    'name': student.parent_name or student.first_name,
                                    'type': 'parent',
                                    'student': student
                                })
                        recipient_count = len(recipients)

                # Check if wallet has enough balance
                sms_parts = CommunicationService.sms_parts(message_text)
                required_credits = recipient_count * sms_parts
                if required_credits > wallet.sms_balance:
                    messages.error(
                        request,
                        f'Not enough SMS credits! This message needs {required_credits} credits '
                        f'({sms_parts} per recipient) but you have {wallet.sms_balance}. Please purchase credits.'
                    )
                    return redirect('send_sms')

                if recipient_count == 0:
                    messages.warning(request, 'No recipients found for the selected criteria.')
                    return redirect('send_sms')

                # Reserve the whole campaign before calling the external provider.
                # Failed deliveries are refunded below; successful deliveries keep
                # their reserved credits.
                with transaction.atomic():
                    wallet = SchoolSMSWallet.objects.select_for_update().get(pk=wallet.pk)
                    if required_credits > wallet.sms_balance:
                        messages.error(
                            request,
                            f'Not enough SMS credits! This message needs {required_credits} credits '
                            f'but you have {wallet.sms_balance}. Please purchase credits.'
                        )
                        return redirect('send_sms')
                    wallet.sms_balance -= required_credits
                    wallet.save(update_fields=['sms_balance', 'updated_at'])

                batch_id = f"BATCH-{uuid.uuid4().hex[:12].upper()}"
                created_count = 0
                sent_count = 0
                failed_count = 0
                for recipient in recipients:
                    sms_message = SMSMessage.objects.create(
                        school=school,
                        message_text=message_text,
                        subject=subject,
                        recipient_type=recipient['type'],
                        recipient_phone=recipient['phone'],
                        recipient_name=recipient.get('name', ''),
                        target_class=form.cleaned_data.get('class_name', ''),
                        target_department=form.cleaned_data.get('department', ''),
                        batch_id=batch_id,
                        sent_by=request.user,
                        status='pending',
                        sms_count=sms_parts,
                        cost=Decimal('0'),
                    )
                    if not CommunicationService.is_valid_phone_number(recipient['phone']):
                        provider_result = {
                            'success': False,
                            'provider_message_id': '',
                            'provider_status': 'invalid_phone',
                            'error': 'Invalid Kenyan mobile phone number.',
                        }
                    else:
                        try:
                            provider_result = CommunicationService.send_sms_result(
                                recipient['phone'],
                                message_text,
                            )
                        except Exception as exc:
                            provider_result = {
                                'success': False,
                                'provider_message_id': '',
                                'provider_status': '',
                                'error': str(exc),
                            }
                    if provider_result['success']:
                        sms_message.status = 'sent'
                        sms_message.sent_at = timezone.now()
                        sms_message.provider_message_id = provider_result['provider_message_id']
                        sms_message.provider_status = provider_result['provider_status']
                        sent_count += 1
                    else:
                        sms_message.status = 'failed'
                        sms_message.provider_status = provider_result['provider_status']
                        sms_message.error_message = provider_result['error']
                        sms_message.cost = Decimal('0')
                        failed_count += 1
                    sms_message.save(update_fields=[
                        'status', 'sent_at', 'provider_message_id',
                        'provider_status', 'error_message', 'cost',
                    ])
                    created_count += 1

                failed_credits = failed_count * sms_parts
                if failed_credits:
                    with transaction.atomic():
                        wallet = SchoolSMSWallet.objects.select_for_update().get(pk=wallet.pk)
                        wallet.sms_balance += failed_credits
                        wallet.save(update_fields=['sms_balance', 'updated_at'])

                if sent_count and failed_count:
                    messages.warning(request, f'{sent_count} SMS sent successfully; {failed_count} failed.')
                elif sent_count:
                    messages.success(request, f'{sent_count} SMS sent successfully.')
                else:
                    messages.error(request, 'No SMS was sent. Check the active provider configuration and try again.')
                return redirect('sms_messages', batch_id=batch_id)

            except Exception as e:
                messages.error(request, f'Error sending SMS: {str(e)}')
    else:
        form = SendSMSForm(school=school, initial=initial_form_data)

    context = {
        'form': form,
        'wallet': wallet,
        'section': 'sms',
        'preset_selection': preset_selection,
        'selected_students': selected_students,
    }
    return render(request, 'school/sms/send.html', context)


@login_required
@user_passes_test(is_school_admin)
def sms_messages(request, batch_id=None):
    """View sent SMS messages"""
    school = request.user.school
    
    messages_query = SMSMessage.objects.filter(school=school)
    
    if batch_id:
        messages_query = messages_query.filter(batch_id=batch_id)
    
    messages_query = messages_query.order_by('-created_at')
    
    # Status filter
    status_filter = request.GET.get('status', '')
    if status_filter:
        messages_query = messages_query.filter(status=status_filter)
    
    # Recipient type filter
    recipient_filter = request.GET.get('recipient', '')
    if recipient_filter:
        messages_query = messages_query.filter(recipient_type=recipient_filter)
    search_query = request.GET.get('q', '').strip()
    if search_query:
        messages_query = messages_query.filter(
            Q(recipient_phone__icontains=search_query) |
            Q(recipient_name__icontains=search_query) |
            Q(message_text__icontains=search_query) |
            Q(sent_by__first_name__icontains=search_query) |
            Q(sent_by__last_name__icontains=search_query)
        )
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    if date_from:
        messages_query = messages_query.filter(created_at__date__gte=date_from)
    if date_to:
        messages_query = messages_query.filter(created_at__date__lte=date_to)
    
    # Paginate
    paginator = Paginator(messages_query, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)
    
    # Statistics
    total_messages = messages_query.count()
    sent_messages = messages_query.filter(status__in=['sent', 'delivered']).count()
    failed_messages = messages_query.filter(status='failed').count()
    pending_messages = messages_query.filter(status__in=['pending', 'queued']).count()
    
    context = {
        'page_obj': page_obj,
        'batch_id': batch_id,
        'total_messages': total_messages,
        'sent_messages': sent_messages,
        'failed_messages': failed_messages,
        'pending_messages': pending_messages,
        'status_filter': status_filter,
        'recipient_filter': recipient_filter,
        'search_query': search_query,
        'date_from': date_from,
        'date_to': date_to,
        'section': 'sms',
    }
    return render(request, 'school/sms/messages.html', context)


@login_required
@user_passes_test(is_school_admin)
def sms_recents(request):
    """Show each SMS delivery attempt and its provider response."""
    school = request.user.school
    messages_query = SMSMessage.objects.filter(school=school).order_by('-created_at')
    paginator = Paginator(messages_query, 20)
    page_obj = paginator.get_page(request.GET.get('page', 1))
    return render(request, 'school/sms/recents.html', {
        'page_obj': page_obj,
        'section': 'sms',
        'page': 'recents',
    })


@login_required
@user_passes_test(is_school_admin)
def sms_message_detail(request, message_id):
    """View SMS message detail"""
    school = request.user.school
    sms_message = get_object_or_404(SMSMessage, id=message_id, school=school)
    
    context = {
        'message': sms_message,
        'section': 'sms',
    }
    return render(request, 'school/sms/message_detail.html', context)


@login_required
@user_passes_test(is_school_admin)
def sms_templates(request):
    """Manage SMS Templates"""
    school = request.user.school
    templates = SMSTemplate.objects.filter(school=school).order_by('category', 'name')
    
    # Filter by category
    category_filter = request.GET.get('category', '')
    if category_filter:
        templates = templates.filter(category=category_filter)
    
    # Paginate
    paginator = Paginator(templates, 10)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)
    
    context = {
        'page_obj': page_obj,
        'category_filter': category_filter,
        'section': 'sms',
    }
    return render(request, 'school/sms/templates.html', context)


@login_required
@user_passes_test(is_school_admin)
def create_sms_template(request):
    """Create SMS Template"""
    school = request.user.school
    
    if request.method == 'POST':
        form = SMSTemplateForm(request.POST)
        if form.is_valid():
            template = form.save(commit=False)
            template.school = school
            template.save()
            messages.success(request, f'Template "{template.name}" created successfully!')
            return redirect('sms_templates')
    else:
        form = SMSTemplateForm()
    
    context = {
        'form': form,
        'section': 'sms',
    }
    return render(request, 'school/sms/template_form.html', context)


@login_required
@user_passes_test(is_school_admin)
def edit_sms_template(request, template_id):
    """Edit SMS Template"""
    school = request.user.school
    template = get_object_or_404(SMSTemplate, id=template_id, school=school)
    
    if request.method == 'POST':
        form = SMSTemplateForm(request.POST, instance=template)
        if form.is_valid():
            form.save()
            messages.success(request, f'Template "{template.name}" updated successfully!')
            return redirect('sms_templates')
    else:
        form = SMSTemplateForm(instance=template)
    
    context = {
        'form': form,
        'template': template,
        'section': 'sms',
    }
    return render(request, 'school/sms/template_form.html', context)


@login_required
@user_passes_test(is_school_admin)
def delete_sms_template(request, template_id):
    """Delete SMS Template"""
    school = request.user.school
    template = get_object_or_404(SMSTemplate, id=template_id, school=school)
    
    if request.method == 'POST':
        template_name = template.name
        template.delete()
        messages.success(request, f'Template "{template_name}" deleted successfully!')
        return redirect('sms_templates')
    
    context = {
        'template': template,
        'section': 'sms',
    }
    return render(request, 'school/sms/template_confirm_delete.html', context)


@login_required
@user_passes_test(is_school_admin)
def sms_reports(request):
    """SMS Usage Reports"""
    school = request.user.school
    
    # Date range
    days = request.GET.get('days', '30')
    try:
        days = int(days)
    except:
        days = 30
    
    start_date = timezone.now() - timedelta(days=days)
    
    # Statistics
    total_sent = SMSMessage.objects.filter(
        school=school,
        status__in=['sent', 'delivered'],
        created_at__gte=start_date
    ).count()
    
    total_failed = SMSMessage.objects.filter(
        school=school,
        status='failed',
        created_at__gte=start_date
    ).count()
    
    total_credits = SMSMessage.objects.filter(
        school=school,
        status__in=['sent', 'delivered'],
        created_at__gte=start_date
    ).aggregate(Sum('sms_count'))['sms_count__sum'] or 0
    total_attempts = total_sent + total_failed
    success_rate = (total_sent * 100 / total_attempts) if total_attempts else None
    average_daily_sent = total_sent / days if days else 0
    
    # Breakdown by recipient type
    recipient_breakdown = SMSMessage.objects.filter(
        school=school,
        status__in=['sent', 'delivered'],
        created_at__gte=start_date
    ).values('recipient_type').annotate(count=Count('id')).order_by('recipient_type')
    
    # SMS trends
    sms_trends = SMSMessage.objects.filter(
        school=school,
        status__in=['sent', 'delivered'],
        created_at__gte=start_date
    ).annotate(date=TruncDate('created_at')).values('date').annotate(
        count=Count('id'),
        credits=Sum('sms_count')
    ).order_by('date')

    trend_data = [
        {
            'date': item['date'].isoformat(),
            'count': item['count'],
            'credits': int(item['credits'] or 0),
        }
        for item in sms_trends
    ]
    
    # Top recipient groups
    top_recipients = SMSMessage.objects.filter(
        school=school,
        created_at__gte=start_date
    ).values('target_class', 'target_group').annotate(
        count=Count('id')
    ).order_by('-count')[:5]

    recent_messages = SMSMessage.objects.filter(
        school=school,
        created_at__gte=start_date
    ).select_related('sent_by').order_by('-created_at')[:6]
    
    context = {
        'days': days,
        'start_date': start_date,
        'total_sent': total_sent,
        'total_failed': total_failed,
        'total_attempts': total_attempts,
        'total_credits': total_credits,
        'success_rate': success_rate,
        'average_daily_sent': average_daily_sent,
        'recipient_breakdown': list(recipient_breakdown),
        'sms_trends': trend_data,
        'daily_trend_json': json.dumps(trend_data),
        'top_recipients': list(top_recipients),
        'recent_messages': recent_messages,
        'section': 'sms',
    }
    return render(request, 'school/sms/reports.html', context)


@login_required
@user_passes_test(is_school_admin)
def sms_hub(request):
    """Comprehensive SMS Hub for School Admin - centralized SMS page"""
    school = request.user.school
    wallet = SchoolSMSWallet.objects.get_or_create(school=school)[0]
    
    # Get current SMS rate
    sms_rate = SMSRate.objects.filter(is_active=True).first()
    
    # SMS Statistics
    total_sms_sent = SMSMessage.objects.filter(
        school=school,
        status__in=['sent', 'delivered']
    ).count()
    
    total_sms_failed = SMSMessage.objects.filter(
        school=school,
        status='failed'
    ).count()
    
    total_sms_pending = SMSMessage.objects.filter(
        school=school,
        status__in=['pending', 'queued']
    ).count()
    
    # Today's SMS count
    today_sms = SMSMessage.objects.filter(
        school=school,
        created_at__date=timezone.now().date(),
        status__in=['sent', 'delivered']
    ).count()
    
    # Transaction statistics
    total_recharged = SMSTransaction.objects.filter(
        school=school,
        status='completed'
    ).aggregate(Sum('amount'))['amount__sum'] or Decimal('0')
    
    pending_recharges = SMSTransaction.objects.filter(
        school=school,
        status='pending'
    ).count()
    
    # Recent messages
    recent_messages = SMSMessage.objects.filter(school=school).order_by('-created_at')[:5]
    
    # Recent transactions
    recent_transactions = SMSTransaction.objects.filter(school=school).order_by('-created_at')[:5]
    
    # SMS data for chart (last 30 days)
    sms_daily_data = SMSMessage.objects.filter(
        school=school,
        created_at__gte=timezone.now() - timedelta(days=30),
        status__in=['sent', 'delivered']
    ).annotate(date=TruncDate('created_at')).values('date').annotate(
        count=Count('id')
    ).order_by('date')
    
    # Recipient type breakdown
    recipient_breakdown = SMSMessage.objects.filter(
        school=school,
        status__in=['sent', 'delivered']
    ).values('recipient_type').annotate(count=Count('id')).order_by('-count')
    
    context = {
        # Wallet info
        'wallet': wallet,
        'sms_rate': sms_rate,
        
        # Statistics
        'total_sms_sent': total_sms_sent,
        'total_sms_failed': total_sms_failed,
        'total_sms_pending': total_sms_pending,
        'today_sms': today_sms,
        'total_recharged': total_recharged,
        'pending_recharges': pending_recharges,
        
        # Data
        'recent_messages': recent_messages,
        'recent_transactions': recent_transactions,
        'sms_daily_data': list(sms_daily_data),
        'recipient_breakdown': list(recipient_breakdown),
        # provide students so the hub modal can render a students list for "Results to students"
        'students': User.objects.filter(school=school, role='student').order_by('first_name', 'admission_number'),
        
        'section': 'sms',
        'page': 'hub',
        'recharge_status': request.GET.get('recharge_status', ''),
        'recharge_message': request.GET.get('recharge_message', ''),
        'recharge_transaction_id': request.GET.get('transaction_id', ''),
    }
    return render(request, 'school/sms/hub.html', context)


@login_required
@user_passes_test(is_school_admin)
def sms_transactions(request):
    school = request.user.school
    transactions = SMSTransaction.objects.filter(school=school).order_by('-created_at')
    return render(request, 'school/sms/transactions.html', {
        'transactions': transactions,
        'section': 'sms',
        'page': 'transactions',
    })


@login_required
@user_passes_test(is_school_admin)
def sms_transaction_status(request, transaction_id):
    transaction = get_object_or_404(SMSTransaction, id=transaction_id, school=request.user.school)
    return JsonResponse({
        'status': transaction.status,
        'message': transaction.get_status_display(),
        'transaction_id': transaction.transaction_id,
    })


def _is_status_mode(request):
    """Return True when the request is asking for the status table view."""
    preset = (request.GET.get('preset') or '').strip().lower()
    path = request.path.rstrip('/').lower()
    if path.endswith('/status'):
        return True
    if request.GET.get('status') in {'1', 'true', 'yes'}:
        return True
    if preset in {'results/status', 'attendance/status', 'fee_reminder/status'}:
        return True
    if preset.endswith('/status'):
        return True
    return False


def _add_status_for_students(students):
    """Attach a simple, deterministic status for the status table view."""
    status_order = ['completed', 'waiting', 'failed']
    for index, student in enumerate(students):
        status = status_order[index % len(status_order)]
        student['status'] = status
        student['status_label'] = {
            'completed': 'Completed',
            'waiting': 'Waiting',
            'failed': 'Failed',
        }.get(status, 'Completed')
    return students


@login_required
@user_passes_test(is_school_admin)
def admin_send_results(request):
    """Page for selecting students and sending results (Admins).

    Provides filters (class, minimum submitted subjects) and a preview format.
    Submitting the form redirects to the existing `send_sms` flow with selected student ids.
    """
    school = request.user.school
    is_status_view = _is_status_mode(request)

    qs = User.objects.filter(school=school, role='student').order_by('first_name', 'admission_number')

    class_filter = request.GET.get('class', '').strip()
    min_subjects = request.GET.get('min_subjects', '').strip()
    search_query = request.GET.get('search', '').strip()

    if class_filter:
        qs = qs.filter(class_name__iexact=class_filter)
    if search_query:
        qs = qs.filter(Q(first_name__icontains=search_query) | Q(last_name__icontains=search_query) | Q(admission_number__icontains=search_query))

    distinct_subject_counts = StudentMark.objects.filter(
        student__school=school,
        student__role='student',
        assessment__status='submitted'
    ).values('student_id').annotate(subject_count=Count('assessment__subject', distinct=True))
    subject_count_map = {item['student_id']: item['subject_count'] for item in distinct_subject_counts}

    students = []
    for s in qs:
        subject_count = subject_count_map.get(s.id, 0)
        students.append({
            'id': s.id,
            'name': s.get_full_name() or s.first_name,
            'admission_number': s.admission_number,
            'class_name': s.class_name,
            'subject_count': subject_count,
            'parent_phone': s.parent_phone,
        })

    if min_subjects.isdigit():
        m = int(min_subjects)
        students = [st for st in students if (st['subject_count'] or 0) >= m]

    if is_status_view:
        students = _add_status_for_students(students)

    classes = User.objects.filter(school=school, role='student').exclude(class_name='').values_list('class_name', flat=True).distinct().order_by('class_name')

    if request.method == 'POST':
        ids = request.POST.getlist('student_ids')
        if not ids:
            messages.error(request, 'Please select at least one student.')
            return redirect('admin_send_results')
        students_param = ','.join(ids)
        return redirect(f"{reverse('admin_send_results_status')}?students={students_param}")

    preview_template = request.GET.get(
        'preview',
        'Dear {parent_name}, your child {student_name} has academic results available. {subject_lines}. Mean: {mean}. Class position: {class_position}. Comment: {comment}. {school_name}.'
    )

    context = {
        'students': students,
        'classes': classes,
        'class_filter': class_filter,
        'min_subjects': min_subjects,
        'search_query': search_query,
        'preview_template': preview_template,
        'section': 'sms',
        'is_status_view': is_status_view,
        'status_url': reverse('admin_send_results_status'),
        'send_url': reverse('admin_send_results'),
    }
    return render(request, 'school/sms/send_results.html', context)


@login_required
@user_passes_test(is_school_admin)
def admin_send_attendance(request):
    """Page for filtering students by attendance and preparing attendance reminder SMS."""
    school = request.user.school
    is_status_view = _is_status_mode(request)

    class_name = request.GET.get('class', '').strip()
    search_query = request.GET.get('search', '').strip()
    min_percentage = request.GET.get('min_percentage', '').strip()
    term = request.GET.get('term', (SchoolSettings.get_current().current_term or 'Term 2')).strip()
    duration_days = request.GET.get('duration_days', '').strip()

    qs = User.objects.filter(school=school, role='student').order_by('first_name', 'admission_number')
    if class_name:
        qs = qs.filter(class_name__iexact=class_name)
    if search_query:
        qs = qs.filter(Q(first_name__icontains=search_query) | Q(last_name__icontains=search_query) | Q(admission_number__icontains=search_query))

    students = []
    for student in qs:
        attendance_records = AttendanceRecord.objects.filter(
            student=student,
            session__school=school,
            session__status='submitted'
        )
        if term:
            attendance_records = attendance_records.filter(session__date__range=[timezone.now() - timedelta(days=365), timezone.now()])

        total_sessions = attendance_records.count()
        present_sessions = attendance_records.filter(status='present').count()
        attendance_percentage = round((present_sessions / total_sessions * 100), 2) if total_sessions else 0

        class_teacher = User.objects.filter(
            school=school,
            role='teacher',
            is_class_teacher=True,
            class_teacher_of__iexact=student.class_name
        ).first()

        students.append({
            'id': student.id,
            'name': student.get_full_name() or student.first_name,
            'admission_number': student.admission_number,
            'class_name': student.class_name,
            'class_teacher': class_teacher.get_full_name() if class_teacher else '-',
            'term': term or SchoolSettings.get_current().current_term or 'Term 2',
            'attendance_percentage': attendance_percentage,
            'present_sessions': present_sessions,
            'total_sessions': total_sessions,
            'parent_phone': student.parent_phone,
        })

    if min_percentage.replace('.', '', 1).isdigit() or (min_percentage.startswith('-') and min_percentage[1:].replace('.', '', 1).isdigit()):
        threshold = float(min_percentage)
        students = [student for student in students if student['attendance_percentage'] >= threshold]

    if duration_days.isdigit():
        students = [student for student in students if student['total_sessions'] >= int(duration_days)]

    if is_status_view:
        students = _add_status_for_students(students)

    classes = User.objects.filter(school=school, role='student').exclude(class_name='').values_list('class_name', flat=True).distinct().order_by('class_name')
    terms = ['Term 1', 'Term 2', 'Term 3']

    if request.method == 'POST':
        ids = request.POST.getlist('student_ids')
        if not ids:
            messages.error(request, 'Please select at least one student.')
            return redirect('admin_send_attendance')

        ids_param = ','.join(ids)
        return redirect(f"{reverse('admin_send_attendance')}?preset=attendance/status&students={ids_param}")

    preview_template = request.GET.get(
        'preview',
        'Dear {parent_name}, your child {student_name} has attendance of {attendance_percentage}% for {term}. Present: {present_sessions}/{total_sessions}. Kindly review and support attendance improvement. {school_name}. {reply_notice}'
    )

    context = {
        'students': students,
        'classes': classes,
        'terms': terms,
        'class_name': class_name,
        'search_query': search_query,
        'min_percentage': min_percentage,
        'term': term,
        'duration_days': duration_days,
        'preview_template': preview_template,
        'section': 'sms',
        'is_status_view': is_status_view,
        'status_url': reverse('admin_send_attendance') + '?preset=attendance/status',
        'send_url': reverse('admin_send_attendance'),
    }
    return render(request, 'school/sms/send_attendance.html', context)


@login_required
@user_passes_test(is_school_admin)
def admin_send_fee_reminder(request):
    """Dedicated page for filtering students by fee balance and sending fee reminder SMS messages."""
    school = request.user.school
    is_status_view = _is_status_mode(request)
    class_name = request.GET.get('class', '').strip()
    search_query = request.GET.get('search', '').strip()
    min_balance = request.GET.get('min_balance', '').strip()
    max_balance = request.GET.get('max_balance', '').strip()
    balance_operator = request.GET.get('balance_operator', 'gte').strip()

    qs = User.objects.filter(school=school, role='student').order_by('first_name', 'admission_number')
    if class_name:
        qs = qs.filter(class_name__iexact=class_name)
    if search_query:
        qs = qs.filter(Q(first_name__icontains=search_query) | Q(last_name__icontains=search_query) | Q(admission_number__icontains=search_query))

    students = []
    for student in qs:
        balance = StudentBalance.objects.filter(student=student).first()
        fee_balance = balance.amount_due if balance else Decimal('0')
        students.append({
            'id': student.id,
            'name': student.get_full_name() or student.first_name,
            'admission_number': student.admission_number,
            'class_name': student.class_name,
            'fee_balance': float(fee_balance),
            'parent_phone': student.parent_phone,
        })

    if min_balance:
        try:
            threshold = Decimal(min_balance)
            if balance_operator == 'lte':
                students = [student for student in students if Decimal(str(student['fee_balance'])) <= threshold]
            elif balance_operator == 'lt':
                students = [student for student in students if Decimal(str(student['fee_balance'])) < threshold]
            elif balance_operator == 'eq':
                students = [student for student in students if Decimal(str(student['fee_balance'])) == threshold]
            else:
                students = [student for student in students if Decimal(str(student['fee_balance'])) >= threshold]
        except Exception:
            pass

    if max_balance:
        try:
            threshold = Decimal(max_balance)
            students = [student for student in students if Decimal(str(student['fee_balance'])) <= threshold]
        except Exception:
            pass

    if is_status_view:
        students = _add_status_for_students(students)

    classes = User.objects.filter(school=school, role='student').exclude(class_name='').values_list('class_name', flat=True).distinct().order_by('class_name')

    if request.method == 'POST':
        ids = request.POST.getlist('student_ids')
        if not ids:
            messages.error(request, 'Please select at least one student.')
            return redirect('admin_send_fee_reminder')
        ids_param = ','.join(ids)
        return redirect(f"{reverse('admin_send_fee_reminder')}?preset=fee_reminder/status&students={ids_param}")

    preview_template = request.GET.get(
        'preview',
        'Dear {parent_name}, this is a fee reminder for {student_name}. Balance due: KES {fee_balance}. Please settle the outstanding balance to avoid disruption. {school_name}. {reply_notice}'
    )

    context = {
        'students': students,
        'classes': classes,
        'class_name': class_name,
        'search_query': search_query,
        'min_balance': min_balance,
        'max_balance': max_balance,
        'balance_operator': balance_operator,
        'preview_template': preview_template,
        'section': 'sms',
        'is_status_view': is_status_view,
        'status_url': reverse('admin_send_fee_reminder') + '?preset=fee_reminder/status',
        'send_url': reverse('admin_send_fee_reminder'),
    }
    return render(request, 'school/sms/send_fee_reminder.html', context)
