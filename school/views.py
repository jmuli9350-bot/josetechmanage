from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import make_password
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import PlatformSettings
from django.views.decorators.http import require_POST
from django.conf import settings
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_protect
from django.views.decorators.cache import cache_page
from django.middleware.csrf import get_token
from django.http import JsonResponse, HttpResponse
from django.db.models import Q, Sum, Count, F, ExpressionWrapper, DecimalField, Prefetch, Avg, Max, Min
from django.db import connection, IntegrityError, DatabaseError, OperationalError, ProgrammingError, transaction
from django.utils import timezone
from datetime import datetime, timedelta, date
import json
import csv
import io
import re
import base64
import threading
from decimal import Decimal
import requests
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak

from django.core.management import call_command
from django.core.mail import send_mail, EmailMessage
from django.template.loader import render_to_string
from .communication_service import CommunicationService
from .models import (
    User, StudentBalance, Invoice, InvoiceItem, Payment, 
    PaymentCategory, Expense, InvoiceSent, Notification,
    Subject, Assessment, StudentMark, Department, Stream, SchoolClass, SchoolSettings,
    Package, School, ActivationCode, PendingSchoolRegistration, Subscription,
    AttendanceSession, AttendanceRecord,
    Supplier, Product, Purchase, Sale, Assignment, AssignmentOpen, SchoolPathway
)
from django.core.exceptions import ValidationError
from django.utils.text import slugify
from django.contrib.auth.decorators import login_required
from django.contrib import messages


def get_current_school(request):
    if getattr(request, 'current_school', None):
        return request.current_school
    if request.user.is_authenticated:
        return getattr(request.user, 'school', None)


def get_school_settings(request):
    return SchoolSettings.get_for_school(get_current_school(request))


def _get_login_school_for_user(user, login_school=None):
    if getattr(user, 'school', None):
        return user.school
    return login_school


@login_required
def admins_sms_entry(request):
    """Entry point for /admins/sms/ — route users to the correct SMS hub.
    - School admins are redirected to the school SMS hub (`admin_sms_hub`).
    - Site admins are redirected to the canonical site-wide SMS hub.
    - Other users are redirected to the main dashboard with an error.
    """
    # School admin => school-level hub
    if getattr(request.user, 'role', '') == 'school_admin':
        return redirect('admin_sms_hub')

    # Site admin => call site admin SMS dashboard view directly
    if request.user.is_superuser or getattr(request.user, 'role', '') == 'site_admin':
        return redirect('superadmin_sms_hub')
    messages.error(request, 'Access denied')
    return redirect('dashboard')


@login_required
def accounts_settings(request):
    # Allow site_admin, school_admin and accounts_clerk to view settings.
    # Only site_admin and school_admin may promote clerks.
    if request.user.role not in ['site_admin', 'school_admin', 'accounts_clerk']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    school_settings = get_school_settings(request)
    clerks = User.objects.filter(role='accounts_clerk', school=current_school)

    # Current finance/dashboard feature settings for accounts clerks
    try:
        clerk_dashboard_features = json.loads(school_settings.clerk_dashboard_features)
    except Exception:
        clerk_dashboard_features = {
            'financial_summary': True,
            'payment_history': True,
            'invoice_list': True,
            'student_balances': True,
            'expense_tracking': True,
            'reports': True,
            'pos_access': True,
        }

    # POS products and current selection
    products = Product.objects.filter(school=current_school, is_active=True)
    from .models import POSSetting
    pos_setting = POSSetting.objects.filter(school=current_school).first()
    current_pos_product_id = pos_setting.default_product_id if pos_setting else None
    current_included_product_ids = list(pos_setting.included_products.values_list('id', flat=True)) if pos_setting else []
    current_show_net_income = pos_setting.show_net_income if pos_setting else True
    current_low_stock_level = pos_setting.low_stock_notification_level if pos_setting else 5
    categories = list(pos_setting.pos_categories) if pos_setting else []

    can_promote = request.user.role in ['site_admin', 'school_admin']

    if request.method == 'POST':
        action = request.POST.get('action')

        # handle POS setting form: save default product, included products, show_net_income, low stock level
        if action == 'save_notification_duration':
            expiry_days = request.POST.get('notification_expiry_days', school_settings.notification_expiry_days)
            try:
                school_settings.notification_expiry_days = max(int(expiry_days), 0)
                school_settings.save()
                messages.success(request, 'Notification duration saved successfully.')
            except (TypeError, ValueError):
                messages.error(request, 'Invalid notification duration. Please enter a valid number.')
            return redirect('accounts_settings')

        if action == 'save_pos_settings':
            pos_setting, created = POSSetting.objects.get_or_create(school=current_school)

            # default product (single)
            prod_id = request.POST.get('pos_product_id')
            if prod_id:
                try:
                    prod = Product.objects.filter(pk=int(prod_id), school=current_school).first()
                except (ValueError, TypeError):
                    prod = None
                if not prod and prod_id:
                    messages.error(request, 'Selected default product not found.')
                    return redirect('accounts_settings')
            else:
                prod = pos_setting.default_product if pos_setting and pos_setting.pk else None
            pos_setting.default_product = prod

            # included products (multiple)
            included_ids = request.POST.getlist('pos_products')
            included_qs = Product.objects.filter(pk__in=[int(i) for i in included_ids if i], school=current_school)
            # save M2M after saving instance

            # show net income
            pos_setting.show_net_income = (request.POST.get('show_net_income') == 'on')

            # low stock level
            low_level = request.POST.get('low_stock_level')
            try:
                pos_setting.low_stock_notification_level = int(low_level) if low_level is not None and low_level != '' else pos_setting.low_stock_notification_level
            except (ValueError, TypeError):
                messages.error(request, 'Invalid low stock level.')
                return redirect('accounts_settings')

            # product categories
            categories = request.POST.getlist('pos_categories')
            normalized = []
            for category in categories:
                cat = category.strip()
                if cat and cat.lower() not in [c.lower() for c in normalized]:
                    normalized.append(cat)
            pos_setting.pos_categories = normalized

            pos_setting.save()
            pos_setting.included_products.set(included_qs)

            messages.success(request, 'POS settings saved.')
            return redirect('accounts_settings')

        if action == 'save_finance_settings':
            school_settings.clerk_can_send_invoices = request.POST.get('clerk_can_send_invoices') == 'on'
            school_settings.clerk_can_record_payments = request.POST.get('clerk_can_record_payments') == 'on'
            school_settings.clerk_can_record_expenses = request.POST.get('clerk_can_record_expenses') == 'on'
            school_settings.clerk_can_delete_records = request.POST.get('clerk_can_delete_records') == 'on'

            clerk_dashboard_features['financial_summary'] = request.POST.get('dashboard_financial_summary') == 'on'
            clerk_dashboard_features['payment_history'] = request.POST.get('dashboard_payment_history') == 'on'
            clerk_dashboard_features['invoice_list'] = request.POST.get('dashboard_invoice_list') == 'on'
            clerk_dashboard_features['student_balances'] = request.POST.get('dashboard_student_balances') == 'on'
            clerk_dashboard_features['expense_tracking'] = request.POST.get('dashboard_expense_tracking') == 'on'
            clerk_dashboard_features['reports'] = request.POST.get('dashboard_reports') == 'on'
            clerk_dashboard_features['pos_access'] = request.POST.get('dashboard_pos_access') == 'on'

            school_settings.clerk_dashboard_features = json.dumps(clerk_dashboard_features)
            school_settings.save()
            messages.success(request, 'Finance access settings saved.')
            return redirect('accounts_settings')

        # Promotion action - only allow if user has permission
        if action == 'promote':
            if not can_promote:
                messages.error(request, 'You do not have permission to promote users.')
                return redirect('accounts_settings')

            user_id = request.POST.get('user_id')
            set_password = request.POST.get('set_password') == 'on'

            target = User.objects.filter(pk=user_id, school=current_school).first()
            if not target:
                messages.error(request, 'User not found or not part of this school.')
                return redirect('accounts_settings')

            target.role = 'school_admin'
            target.is_staff = True
            target.is_superuser = False
            new_password = None
            if set_password:
                import secrets
                new_password = secrets.token_urlsafe(12)[:12]
                target.set_password(new_password)
            target.save()
            if set_password and new_password:
                messages.success(request, f'Promoted {target.username}. New password: {new_password}')
            else:
                messages.success(request, f'Promoted {target.username} to school admin.')

        return redirect('accounts_settings')

    return render(request, 'school/accounts/settings.html', {
        'section': 'settings',
        'clerks': clerks,
        'school': current_school,
        'products': products,
        'current_pos_product_id': current_pos_product_id,
        'current_included_product_ids': current_included_product_ids,
        'current_show_net_income': current_show_net_income,
        'current_low_stock_level': current_low_stock_level,
        'categories': categories,
        'can_promote': can_promote,
        'school_settings': school_settings,
        'clerk_dashboard_features': clerk_dashboard_features,
    })


def scope_queryset_to_school(request, queryset, school_field='student__school'):
    if request.user.is_authenticated and getattr(request.user, 'role', '') != 'site_admin':
        current_school = get_current_school(request)
        if current_school:
            return queryset.filter(**{school_field: current_school})
        return queryset.none()
    return queryset


def school_object_filter_kwargs(request, object_type, default_field='student__school'):
    if request.user.is_authenticated and getattr(request.user, 'role', '') != 'site_admin':
        current_school = get_current_school(request)
        if current_school:
            return {default_field: current_school}
    return {}

# Optional import: site_admin's School model may be separate from the primary School model
try:
    from site_admin.models import School as SiteAdminSchool
except Exception:
    SiteAdminSchool = None


def users_for_request(request):
    """Return users visible to the requester within the active school boundary."""
    qs = User.objects.all()
    if not request.user.is_authenticated or request.user.role == 'site_admin':
        return qs

    current_school = getattr(request.user, 'school', None)
    if not current_school:
        try:
            ms = getattr(request.user, 'managed_school', None)
            if ms:
                current_school = getattr(ms, 'school', None)
                if not current_school and getattr(ms, 'id', None):
                    current_school = School.objects.filter(id=ms.id).first()
        except Exception:
            current_school = None
    if current_school:
        qs = qs.filter(school=current_school)
    else:
        qs = qs.none()
    return qs


def build_student_academic_context(student):
    marks = StudentMark.objects.filter(
        student=student,
        assessment__status='submitted',
        assessment__sent_to_students=True
    ).select_related('assessment__subject', 'assessment__teacher')

    subjects = []
    total_score = Decimal('0')
    for mark in marks:
        score = mark.score if mark.score is not None else Decimal('0')
        subjects.append({
            'subject': mark.assessment.subject.name,
            'assessment_type': mark.assessment.assessment_type,
            'score': score,
            'teacher': mark.assessment.teacher.get_full_name(),
            'remarks': mark.remarks or 'No teacher comment provided.',
            'status': mark.assessment.get_status_display(),
        })
        total_score += score

    average_score = (total_score / len(subjects)) if subjects else None

    school_settings = SchoolSettings.get_current()
    return {
        'student': student,
        'subjects': subjects,
        'total_score': total_score,
        'average_score': average_score,
        'report_date': timezone.now(),
        'school_name': school_settings.school_name,
        'school_tagline': school_settings.tagline,
        'school_address': school_settings.school_address,
        'school_phone': school_settings.school_phone,
        'school_email': school_settings.school_email,
        'school_website': school_settings.school_website,
        'school_logo_url': school_settings.school_logo_url,
        'school_footer_text': school_settings.footer_text,
        'report_layout_style': getattr(school_settings, 'report_layout_style', 'modern'),
    }


def send_email(recipient_email, subject, html_body, attachment_name=None):
    if not recipient_email:
        return False

    email = EmailMessage(subject, html_body, None, [recipient_email])
    email.content_subtype = 'html'
    if attachment_name:
        email.attach(attachment_name, html_body, 'text/html')
    try:
        email.send(fail_silently=True)
        return True
    except Exception:
        return False


def send_academic_email(student, subject, html_body, attachment_name=None):
    return send_email(student.email, subject, html_body, attachment_name)


def normalize_phone_number(phone_number):
    if not phone_number:
        return ''
    phone_number = re.sub(r'\s+', '', phone_number)
    if phone_number.startswith('0'):
        return '+254' + phone_number[1:]
    if phone_number.startswith('254'):
        return '+' + phone_number
    if not phone_number.startswith('+'):
        return '+' + phone_number
    return phone_number


def get_user_phone(user):
    return (
        getattr(user, 'phone', '')
        or getattr(user, 'phone_number', '')
        or getattr(user, 'parent_phone', '')
    )


def send_sms(phone_number, message):
    return CommunicationService.send_sms(phone_number, message)


def is_super_admin(user):
    return user.is_superuser or getattr(user, 'role', '') == 'site_admin'


def purge_user_related_data(user):
    """Remove related data that may remain after deleting a user.

    Administrative and leadership roles are protected from deletion here, and
    teacher-submitted assessment data is intentionally preserved.
    """
    # clear notifications created by this user
    Notification.objects.filter(created_by=user).delete()

    # remove the deleted user from notification recipients and delete empty notifications
    notifications = Notification.objects.filter(recipients=user).distinct()
    for notification in notifications:
        notification.recipients.remove(user)
        if not notification.recipients.exists():
            notification.delete()

    if user.role in ['site_admin', 'school_admin', 'accounts_clerk', 'hod_academics', 'hod_sports', 'hod_counselling']:
        return

    if user.role == 'student':
        # remove financial and academic records associated with this student
        StudentBalance.objects.filter(student=user).delete()
        Invoice.objects.filter(student=user).delete()
        Payment.objects.filter(student=user).delete()
        StudentMark.objects.filter(student=user).delete()
        AttendanceRecord.objects.filter(student=user).delete()

        try:
            from payments.models import MpesaPayment, SwiftWalletPayment, PaymentTransaction
            MpesaPayment.objects.filter(student=user).delete()
            SwiftWalletPayment.objects.filter(student=user).delete()
            PaymentTransaction.objects.filter(student=user).delete()
        except ImportError:
            pass

        try:
            from school.templates.finance.models import (
                StudentLedger, Transaction as FinanceTransaction,
                Invoice as FinanceInvoice, Receipt, FeeDiscount, PaymentPlan
            )
            StudentLedger.objects.filter(student=user).delete()
            FinanceTransaction.objects.filter(student=user).delete()
            FinanceInvoice.objects.filter(student=user).delete()
            Receipt.objects.filter(student=user).delete()
            FeeDiscount.objects.filter(student=user).delete()
            PaymentPlan.objects.filter(student=user).delete()
        except ImportError:
            pass

    # Teacher accounts may be deleted without wiping the assessment records they
    # submitted; those records remain and keep the teacher field as NULL.
    if user.role == 'teacher':
        return


@cache_page(60)
def welcome_view(request):
    school_settings = SchoolSettings.get_current()
    context = {
        'school_settings': school_settings,
        'support_whatsapp': (school_settings.support_whatsapp or school_settings.school_phone or '+254 712 345 678').strip(),
        'support_phone': (school_settings.school_phone or school_settings.support_whatsapp or '+254 712 345 678').strip(),
        'support_email': (school_settings.school_email or 'support@josetechmanage.com').strip(),
        'desktop_app_download_url': settings.DESKTOP_APP_DOWNLOAD_URL,
        'desktop_app_available': settings.DESKTOP_APP_DOWNLOAD_URL == '/static/downloads/JoseTechManage.exe',
    }
    return render(request, 'school/welcome.html', context)


def faq_view(request):
    school_settings = SchoolSettings.get_current()
    faqs = [
        {
            'question': 'Who owns EduSMART?',
            'answer': 'EduSMART is founded and led by Joseph Muli, CEO and visionary entrepreneur dedicated to transforming school administration across Africa. Joseph recognized that schools were struggling with outdated systems, manual processes, and disconnected workflows that wasted time and hindered growth. He envisioned a smarter, all-in-one platform that could empower school leaders, streamline operations, and improve communication between administrators, teachers, parents, and students. Under his leadership, EduSMART has evolved into an enterprise-grade school management solution trusted by hundreds of institutions. The platform combines deep understanding of school operations with cutting-edge technology to deliver practical solutions that schools actually need and love to use every day.'
        },
        {
            'question': 'How is security guaranteed in EduSMART?',
            'answer': 'Security is built into the system from the ground up. We protect school data with controlled access, role-based permissions, secure authentication, and structured administration workflows so staff, administrators, teachers, and students only access what they are authorized to see. The platform is designed to help schools maintain clean, reliable, and protected operational data.'
        },
        {
            'question': 'How do I register users in my school?',
            'answer': 'The school administrator can create user accounts from the admin dashboard. Roles can be assigned based on responsibilities such as admin, teacher, student, accountant, and other staff. Once users are added, you can manage permissions, access levels, and class or department assignments from the school administration area.'
        },
        {
            'question': 'Can I have a free trial of EduSMART?',
            'answer': 'Yes. Schools can explore the platform before fully committing, making it easier to understand how the system fits into their day-to-day operations. A free trial gives you the chance to review the core features, test workflows, and see how the platform can support your school before moving to a paid package.'
        },
        {
            'question': 'Can I collect payments from parents directly to my paybill or till?',
            'answer': 'Yes. EduSMART is designed to support school payment workflows in a way that helps administrators collect fees and other charges more efficiently. With the right configuration, schools can manage fees, record payments, and keep a clear trail of transactions while reducing manual errors and reconciliation challenges.'
        },
        {
            'question': 'In case I want assistance, can I be assisted?',
            'answer': 'Absolutely. Our support team is available to guide schools through setup, onboarding, user registration, and troubleshooting. Whether you need help with launch, onboarding, reporting, or day-to-day administration, assistance is available to make sure your team gets the most value from the platform.'
        },
        {
            'question': 'Does it support SMS?',
            'answer': 'Yes. EduSMART supports SMS communication for parent updates, school notices, fee reminders, and alerts. This helps schools communicate faster, especially when they need timely information delivered directly to parents and guardians.'
        },
        {
            'question': 'Can different school roles work on the same system?',
            'answer': 'Yes. The platform is structured for schools with multiple roles working together. Administrators, teachers, clerks, and students can each have their own secure workspace and permissions, creating a simple and organized school environment without unnecessary confusion.'
        },
        {
            'question': 'Is it suitable for both small and growing schools?',
            'answer': 'Yes. EduSMART is flexible enough for schools at different stages of growth. Whether you run a small school that needs cleaner workflows or a growing institution that needs stronger reporting and communication tools, the system can scale with your needs.'
        },
        {
            'question': 'Why should I choose EduSMART over other school systems?',
            'answer': 'It combines operations, communication, payment workflows, and school administration into one practical and easy-to-use system. That means less manual work, better visibility, and a stronger experience for both staff and parents. The goal is simple: help schools run more efficiently while improving trust and service delivery.'
        },
    ]
    context = {
        'faqs': faqs,
        'school_settings': school_settings,
        'support_whatsapp': (school_settings.support_whatsapp or school_settings.school_phone or '+254 712 345 678').strip(),
        'support_phone': (school_settings.school_phone or school_settings.support_whatsapp or '+254 712 345 678').strip(),
        'support_email': (school_settings.school_email or 'support@josetechmanage.com').strip(),
    }
    return render(request, 'school/faqs.html', context)


def _brand_pdf(title, subtitle, sections):
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{title.lower().replace(" ", "-")}.pdf"'
    document = SimpleDocTemplate(
        response, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='BrandTitle', parent=styles['Title'], fontName='Helvetica-Bold', fontSize=27, leading=31, textColor=colors.HexColor('#263878'), alignment=TA_CENTER, spaceAfter=8))
    styles.add(ParagraphStyle(name='BrandSubtitle', parent=styles['Normal'], fontSize=11, leading=16, textColor=colors.HexColor('#52627a'), alignment=TA_CENTER, spaceAfter=20))
    styles.add(ParagraphStyle(name='BrandH2', parent=styles['Heading2'], fontName='Helvetica-Bold', fontSize=16, leading=20, textColor=colors.HexColor('#5b35d5'), spaceBefore=14, spaceAfter=7))
    styles.add(ParagraphStyle(name='BrandBody', parent=styles['BodyText'], fontSize=9.5, leading=14, textColor=colors.HexColor('#24324a'), spaceAfter=6))
    styles.add(ParagraphStyle(name='Callout', parent=styles['BodyText'], fontSize=10, leading=15, textColor=colors.white, backColor=colors.HexColor('#263878'), borderPadding=10, spaceBefore=8, spaceAfter=10))
    story = [Paragraph('EduSMART', styles['BrandTitle']), Paragraph(title, styles['BrandH2']), Paragraph(subtitle, styles['BrandSubtitle'])]
    story.append(Paragraph('A practical guide to running a calmer, clearer, more connected school.', styles['Callout']))
    for heading, intro, items in sections:
        story.append(Paragraph(heading, styles['BrandH2']))
        if intro:
            story.append(Paragraph(intro, styles['BrandBody']))
        rows = [[Paragraph('<b>What you get</b>', styles['BrandBody']), Paragraph('<b>How it works</b>', styles['BrandBody'])]]
        for left, right in items:
            rows.append([Paragraph(left, styles['BrandBody']), Paragraph(right, styles['BrandBody'])])
        table = Table(rows, colWidths=[72 * mm, 91 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e9edff')),
            ('GRID', (0, 0), (-1, -1), .35, colors.HexColor('#d5dced')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ]))
        story.extend([table, Spacer(1, 8)])
    document.build(story)
    return response


def system_docs_pdf(request):
    sections = [
        ('The platform at a glance', 'EduSMART brings school administration, finance, academics, attendance, communication and reporting into one role-aware workspace.', [
            ('Student management', 'Admissions, user accounts, classes, streams, subjects, pathways and school-scoped data.'),
            ('Finance and fees', 'Invoices, payments, balances, expenses, subscriptions, packages and financial summaries.'),
            ('Academic operations', 'Assessments, marks, teacher workflows, assignments, transcripts and learner results.'),
            ('Attendance and communication', 'Attendance sessions, notifications, SMS campaigns, message history and reports.'),
        ]),
        ('Roles and access', 'Every workspace is shaped around the role using it. School data is scoped by school and protected by login and permission checks.', [
            ('Site administrator', 'Manages schools, packages, provider settings, SMS rates, school credit transfers and platform reporting.'),
            ('School administrator', 'Manages people, structure, finance, communication, reports and school settings.'),
            ('Teacher, clerk and other staff', 'Work inside the modules connected to their responsibilities.'),
            ('Students and parents', 'Use the learner-facing workflows available to their accounts.'),
        ]),
        ('Accounts and login', 'Account creation and sign-in are the front door to every school workflow.', [
            ('Creating a school', 'The site administrator registers a school, confirms its identity and activates the school before users begin working.'),
            ('Creating users', 'Create users from User Management, choose the correct role, add contact details, and assign the school, class, stream, department or admission information required by that role.'),
            ('School administrator access', 'A school administrator can manage the school team, structure, settings, fees, communication and reports for the assigned school.'),
            ('Accounts clerk access', 'An accounts clerk works with invoices, payments, balances, expenses, POS and finance reports according to the access enabled by the school administrator.'),
            ('Teacher access', 'Teachers sign in to their teaching workspace for marks, assessments, assignments, attendance and learner results.'),
            ('Login behavior', 'Use the registered username and password. School context is checked so an account cannot work inside another school’s workspace.'),
            ('Account recovery', 'When credentials or access are uncertain, contact the site or school administrator rather than creating duplicate accounts.'),
        ]),
        ('School setup and structure', 'Set the catalogue before daily work begins; clean structure produces cleaner reports.', [
            ('School settings', 'Configure school name, logo, contacts, SMS identity, result notes, reply notices and operational preferences.'),
            ('Classes and streams', 'Create the classes and streams used by the school. These become the choices used in registration, attendance, marks and communication.'),
            ('Subjects and pathways', 'Create subjects, departments and pathways so teachers and learners see relevant academic choices.'),
            ('Departments', 'Use departments for staff organization and department-based communication.'),
            ('User assignments', 'Keep class, stream, role and department fields accurate; they control audience selection and reporting.'),
        ]),
        ('Finance and fee management', 'Finance teams can follow the full trail from an invoice to a recorded payment and an outstanding balance.', [
            ('Create invoices', 'Select a learner, add the charge and save the invoice. Review the amount and due information before publishing.'),
            ('Record payments', 'Record the amount, payment method, payer and reference. The learner balance and payment history update from the transaction.'),
            ('Student balances', 'Use student balances to identify paid, partially paid and outstanding accounts.'),
            ('Expenses', 'Record school expenses with clear descriptions, amounts and references so reports remain useful.'),
            ('Reports', 'Review totals collected, outstanding balances, expenses, invoices and payment history before reconciliation.'),
            ('Access controls', 'School settings can control which finance features clerks can view, create, send or delete.'),
        ]),
        ('Academic and attendance work', 'Academic records become dependable when teachers follow the same sequence every time.', [
            ('Assessments', 'Create or open the relevant assessment, select subject and class, record marks and submit results for review.'),
            ('Results', 'Review submitted marks, correct errors before publishing and use the results communication flow when families need an update.'),
            ('Assignments', 'Create assignments, select recipients, track opens and monitor whether learners have accessed the work.'),
            ('Attendance', 'Create an attendance session, select the class, mark each learner and save the session. Review history for patterns.'),
            ('Reports and transcripts', 'Use academic reports and transcript workflows to present learner performance clearly.'),
        ]),
        ('SMS credit engine', 'The rate is used when a school purchases credits. Sending consumes credits only.', [
            ('Purchase example', 'KES 1,000 at a KES 2 rate creates 500 credits. The purchase rate is stored with the transaction.'),
            ('Message parts', 'GSM-7 messages use 160 characters per part; Unicode messages use 70 characters per part.'),
            ('Campaign check', 'Recipients multiplied by message parts must not exceed the school credit balance.'),
            ('Delivery result', 'Successful recipients consume credits. Invalid numbers and provider failures are marked failed and refunded.'),
        ]),
        ('Connected services', 'The platform connects everyday school work to communication and media services without changing the school team’s workflow.', [
            ('Africa’s Talking', 'The SMS provider sends approved messages and returns delivery responses, provider statuses and message IDs.'),
            ('Persistent media', 'School logos and uploaded media can be stored through the configured media service so they remain available wherever the school team signs in.'),
            ('Payment records', 'Payment gateway records can be reconciled into the relevant finance workflow when the gateway is configured.'),
            ('Privacy and safety', 'Keep credentials private, use the correct school role, verify recipients and review logs when something unexpected happens.'),
        ]),
    ]
    return _brand_pdf('EduSMART System Docs', 'System overview, architecture and rules', sections)


def operations_manual_pdf(request):
    sections = [
        ('Daily launch routine', 'A small rhythm keeps the school workspace healthy and the team confident.', [
            ('Start of day', 'Sign in, review notifications, attendance, pending payments and any failed SMS.'),
            ('During the day', 'Register users, record payments, update attendance, manage assignments and communicate with families.'),
            ('End of day', 'Review reports, reconcile transactions, inspect failed deliveries and confirm important exports.'),
            ('Before publishing', 'Check the school, role, class, phone numbers and target audience before sending or saving.'),
        ]),
        ('How to send SMS safely', 'The sending screen is built to make the safe path the easy path.', [
            ('Select audience', 'Choose one number, parents, students, teachers, a department, a class or selected learners.'),
            ('Write the message', 'Keep messages concise. Long GSM-7 and Unicode messages consume multiple credits.'),
            ('Review balance', 'The screen checks the full campaign cost in credits before contacting Africa’s Talking.'),
            ('Read the log', 'Open Message History to see each recipient, status, provider response, message ID and failure reason.'),
        ]),
        ('SMS administration', 'The site administrator controls the credit supply manually and transparently.', [
            ('Top up provider', 'Purchase SMS credits manually in Africa’s Talking.'),
            ('Set school rate', 'Set the KES rate used to convert school payments into credits.'),
            ('Transfer to school', 'Choose Top Up School Wallet. The live provider balance is checked before credits move.'),
            ('Audit the result', 'The school wallet increases by transferred credits and the provider stock decreases by exactly the same amount.'),
        ]),
        ('When something fails', 'Failure is part of operations; the important thing is that it is visible and reversible.', [
            ('Invalid number', 'The row is marked failed, Africa’s Talking is not called, and its reserved credits return to the wallet.'),
            ('Provider rejection', 'The provider response and reason are saved; valid recipients continue in mixed campaigns.'),
            ('No credits', 'The campaign is blocked before any provider call and the school is directed to purchase credits.'),
            ('Support trail', 'Use the batch ID, recipient row, provider status and timestamp when escalating an issue.'),
        ]),
        ('Go-live checklist', 'A confident launch is a prepared launch.', [
            ('School identity', 'Confirm the school name, logo, contacts, classes, streams, subjects, departments and pathways.'),
            ('People', 'Create the school administrator, accounts clerks, teachers and learners with accurate school assignments.'),
            ('Finance', 'Set fee structures, create a test invoice, record a test payment and verify the learner balance.'),
            ('Communication', 'Set the sender identity, purchase provider credits manually, transfer a small test balance and send a test SMS.'),
            ('Quality check', 'Test one successful message, one invalid number, one failed provider response and review Message History.'),
        ]),
        ('Using the dashboard', 'The dashboard is the team’s launchpad. Use it as a quick status screen, then open the dedicated module for detailed work.', [
            ('Navigation', 'Use the left navigation to move between dashboard overview, users, school settings, finance, attendance, SMS and reports.'),
            ('Notifications', 'Review notification indicators and action messages after saving, approving, sending or rejecting a record.'),
            ('School context', 'Before editing a person or transaction, confirm you are working in the intended school and role workspace.'),
            ('Daily summary', 'Use dashboard totals as a prompt for action, then confirm important figures in the detailed report or transaction list.'),
        ]),
        ('Account creation procedure', 'Use this sequence when onboarding a new member of staff or learner.', [
            ('Prepare details', 'Collect the person’s full name, username, phone or parent phone, role, school, admission number and class or department.'),
            ('Create the account', 'Open User Management, choose Create Account, enter the required details and select the correct role.'),
            ('Verify access', 'Confirm the account appears in the school list and that its class, department or admission details are correct.'),
            ('First login', 'Give the user their credentials securely. Ask them to sign in, confirm their dashboard and report any missing access.'),
            ('Correct mistakes early', 'Edit incorrect school, class, phone or role information before it affects attendance, marks, finance or SMS audiences.'),
        ]),
        ('Finance operating procedure', 'A repeatable finance routine prevents confusion at the end of the term.', [
            ('Register charges', 'Create invoices with the correct learner and amount. Avoid duplicate invoices for the same charge.'),
            ('Receive and record', 'Record payments promptly with method and reference. Never mark a payment complete without evidence.'),
            ('Reconcile', 'Compare payment history with external receipts or statements and resolve missing references.'),
            ('Review balances', 'Use outstanding balances to plan follow-up communication and confirm that the figures match the transaction history.'),
            ('Close the day', 'Review recent payments, pending items, expenses and reports before signing out.'),
        ]),
        ('Communication operating procedure', 'Clear targeting and a visible delivery log make SMS useful rather than risky.', [
            ('Prepare recipients', 'Check parent and staff phone numbers, classes and departments before selecting an audience.'),
            ('Prepare content', 'Write the message, remember GSM-7 and Unicode part limits, and avoid unnecessary long text.'),
            ('Confirm credits', 'The system blocks campaigns that need more credits than the school has.'),
            ('Send and monitor', 'Valid recipients continue even when another recipient is invalid or rejected by the provider.'),
            ('Audit', 'Use Recent Messages for each recipient and Message Details for provider status, message ID and failure reason.'),
        ]),
        ('Troubleshooting guide', 'Most issues can be resolved by checking the context, record and response in that order.', [
            ('Cannot sign in', 'Confirm username, password, school assignment and role. Ask an administrator to verify the account instead of creating a duplicate.'),
            ('Missing learner or staff member', 'Check the school, role, class, stream, department and active status filters.'),
            ('Wrong balance', 'Review completed transactions and the transaction rate used at purchase time; do not infer credits from a current rate.'),
            ('SMS blocked', 'Check available credits, message parts, recipient count and whether the active provider is configured.'),
            ('SMS failed', 'Open the individual delivery row and read the provider status or invalid-phone reason. Valid recipients in the same campaign are not blocked.'),
            ('Report looks wrong', 'Check date range, school context, status filters and whether the underlying transaction or assessment was saved.'),
        ]),
    ]
    return _brand_pdf('EduSMART Operations Manual', 'A lively field guide for school teams', sections)


def register_view(request):
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('ALTER TABLE school_package ADD COLUMN IF NOT EXISTS maintenance_fee numeric(10, 2) NOT NULL DEFAULT 0')
            cursor.execute('ALTER TABLE school_package ADD COLUMN IF NOT EXISTS lifetime_fee numeric(10, 2) NOT NULL DEFAULT 0')
    packages = Package.objects.order_by('price')
    if request.method == 'POST':
        request_id = request.POST.get('pending_request_id')
        code_value = request.POST.get('activation_code', '').strip()
        pending = PendingSchoolRegistration.objects.filter(id=request_id, status='pending').first()
        code = ActivationCode.objects.filter(code__iexact=code_value, used=False).select_related('package').first()
        if not pending:
            messages.error(request, 'Your registration request was not found. Please start again.')
        elif not code:
            messages.error(request, 'Enter a valid activation code issued for this registration.')
        elif pending.activation_code_id and pending.activation_code_id != code.id:
            messages.error(request, 'Use the activation code issued for this registration.')
        elif code.package_id != pending.package_id:
            messages.error(request, 'This activation code does not match the selected package.')
        else:
            try:
                school, username = _complete_pending_registration(pending, code)
                login_url = f"{request.build_absolute_uri('/')}?school_id={school.id}&u={username}"
                return render(request, 'school/activate_success.html', {
                    'school': school,
                    'subscription': school.subscriptions.order_by('-created_at').first(),
                    'code': code,
                    'admin_username': username,
                    'login_url': login_url,
                    'login_school': school,
                })
            except (IntegrityError, ValidationError) as error:
                messages.error(request, str(error))
    return render(request, 'school/register.html', {
        'packages': packages,
    })


def _complete_pending_registration(pending, code):
    with transaction.atomic():
        pending = PendingSchoolRegistration.objects.select_for_update().select_related('package').get(pk=pending.pk)
        code = ActivationCode.objects.select_for_update().select_related('package').get(pk=code.pk)
        if pending.status != 'pending' or code.used:
            raise ValidationError('This registration or activation code has already been completed.')
        if pending.activation_code_id and pending.activation_code_id != code.id:
            raise ValidationError('This activation code was issued for another registration.')
        if code.package_id != pending.package_id:
            raise ValidationError('This activation code does not match the selected package.')
        if User.objects.filter(username=pending.username).exists():
            raise ValidationError('That username is already in use. Contact the site administrator.')

        school = School.objects.create(
            name=pending.school_name,
            email=pending.admin_email,
            phone=pending.admin_phone,
            address=f'{pending.school_location}\n{pending.school_address}',
            is_active=True,
        )
        name_parts = pending.admin_full_name.split()
        admin_user = User.objects.create(
            username=pending.username,
            email=pending.admin_email,
            first_name=name_parts[0] if name_parts else '',
            last_name=' '.join(name_parts[1:]),
            password=pending.password_hash,
            role='school_admin',
            school=school,
            is_active=True,
        )
        start = timezone.now()
        Subscription.objects.create(
            school=school,
            package=code.package,
            start_date=start,
            end_date=start + timezone.timedelta(days=code.package.duration_days),
            active=True,
            activated_by=None,
        )
        code.mark_used(school)
        pending.status = 'activated'
        pending.activated_at = start
        pending.save(update_fields=['status', 'activated_at', 'updated_at'])

        if SiteAdminSchool is not None:
            try:
                base_slug = (slugify(school.name) or 'school')[:80]
                subdomain = base_slug
                counter = 1
                while SiteAdminSchool.objects.filter(subdomain=subdomain).exists():
                    subdomain = f'{base_slug}-{counter}'
                    counter += 1
                SiteAdminSchool.objects.create(
                    name=school.name,
                    email=pending.admin_email,
                    phone=pending.admin_phone,
                    address=school.address,
                    city='',
                    state='',
                    country='Kenya',
                    subdomain=subdomain,
                    school_admin=admin_user,
                )
            except Exception:
                pass
        return school, admin_user.username


@require_POST
@csrf_protect
def save_registration_request(request):
    data = request.POST
    required = ('admin_full_name', 'username', 'admin_email', 'admin_phone', 'school_name', 'school_location', 'school_address', 'password', 'package')
    if any(not data.get(field, '').strip() for field in required):
        return JsonResponse({'ok': False, 'error': 'Complete all registration details before continuing.'}, status=400)
    try:
        package = Package.objects.get(pk=data['package'])
    except (Package.DoesNotExist, ValueError):
        return JsonResponse({'ok': False, 'error': 'The selected package is not available.'}, status=400)
    pending = PendingSchoolRegistration.objects.filter(
        username=data['username'].strip(), status='pending'
    ).first()
    values = {
        'admin_full_name': data['admin_full_name'].strip(),
        'admin_role': data.get('admin_role', '').strip(),
        'username': data['username'].strip(),
        'admin_email': data['admin_email'].strip(),
        'admin_phone': data['admin_phone'].strip(),
        'password_hash': make_password(data['password']),
        'school_name': data['school_name'].strip(),
        'school_type': data.get('school_type', '').strip(),
        'school_location': data['school_location'].strip(),
        'school_address': data['school_address'].strip(),
        'payment_phone': data.get('payment_phone', '').strip(),
        'package': package,
    }
    if pending:
        for field, value in values.items():
            setattr(pending, field, value)
        pending.save()
    else:
        pending = PendingSchoolRegistration.objects.create(**values)
    return JsonResponse({'ok': True, 'request_id': pending.id})


@login_required
def registration_requests(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('dashboard')
    requests = PendingSchoolRegistration.objects.select_related('package', 'activation_code').all()
    return render(request, 'school/superadmin_registration_requests.html', {
        'registration_requests': requests,
        'pending_count': requests.filter(status='pending').count(),
        'section': 'registration_requests',
    })


@require_POST
@login_required
def issue_registration_code(request, registration_id):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('dashboard')
    pending = get_object_or_404(PendingSchoolRegistration.objects.select_related('package'), pk=registration_id)
    if pending.status != 'pending':
        messages.error(request, 'This registration is no longer pending.')
    elif pending.activation_code_id and not pending.activation_code.used:
        school, username = _complete_pending_registration(pending, pending.activation_code)
        messages.success(request, f'{school.name} is activated. The school administrator can now log in as {username}.')
    else:
        code = ActivationCode.objects.create(package=pending.package, issued_by=request.user)
        pending.activation_code = code
        pending.save(update_fields=['activation_code', 'updated_at'])
        school, username = _complete_pending_registration(pending, code)
        messages.success(request, f'{school.name} is activated. The school administrator can now log in as {username}.')
    return redirect('registration_requests')


def registration_request_status(request, registration_id):
    pending = get_object_or_404(PendingSchoolRegistration, pk=registration_id)
    if pending.status == 'activated' and pending.activation_code and pending.activation_code.used_by_id:
        login_url = f"{request.build_absolute_uri('/login/')}?school_id={pending.activation_code.used_by_id}&u={pending.username}"
        return JsonResponse({'status': 'activated', 'login_url': login_url})
    return JsonResponse({'status': pending.status})


@csrf_protect
@ensure_csrf_cookie
def login_view(request):
    get_token(request)
    # If a school_id is provided by the activation success page, show that school's branding.
    login_school = None
    school_id = request.POST.get('school_id') or request.GET.get('school_id')
    query_user = request.POST.get('u') or request.POST.get('username') or request.GET.get('u') or request.GET.get('username')

    try:
        if school_id and str(school_id).isdigit():
            login_school = School.objects.filter(id=int(school_id)).first()

    except (OperationalError, ProgrammingError):
        login_school = None
        query_user = query_user or None

    if request.method == 'POST':
        username = request.POST.get('username', '').strip() or None
        password = request.POST.get('password')
        import logging
        logger = logging.getLogger(__name__)
        db_error = False
        user = None

        def try_authenticate():
            return authenticate(request, username=username, password=password)

        try:
            user = try_authenticate()
        except (OperationalError, ProgrammingError) as e:
            error_text = str(e).lower()
            logger.error(f'DB error during authenticate: {e}', exc_info=True)
            if 'school_user' in error_text or 'relation "school_user"' in error_text:
                try:
                    logger.warning('Missing school_user table; running migrations before retrying login.', exc_info=True)
                    call_command('migrate', interactive=False, verbosity=0, run_syncdb=True)
                    try:
                        user = try_authenticate()
                    except (OperationalError, ProgrammingError) as second_e:
                        logger.error(f'Second authentication attempt after migration failed: {second_e}', exc_info=True)
                        db_error = True
                        messages.error(request, 'The application is still initializing. Please try again in a moment.')
                except Exception as migrate_exc:
                    logger.error(f'Runtime migrations failed during login retry: {migrate_exc}', exc_info=True)
                    db_error = True
                    messages.error(request, 'The application is still initializing. Please try again in a moment.')
            else:
                db_error = True
                messages.error(request, 'The application is still initializing. Please try again in a moment.')
        except Exception as e:
            user = None
            logger.error(f'Unexpected error during authenticate: {e}', exc_info=True)
            messages.error(request, 'An unexpected error occurred. Please try again.')
        if user:
            # Tenant identity comes from the authenticated user's foreign key,
            # never from a school-name or username guess.
            if not login_school:
                login_school = getattr(user, 'school', None)
            # Validate school membership for all user roles (except site_admin and superuser)
            if login_school and not user.is_superuser and getattr(user, 'role', '') != 'site_admin':
                user_school = getattr(user, 'school', None)
                if user_school != login_school:
                    user = None
                    messages.error(request, 'Invalid credentials for this school. Your account is not associated with this school.')
            elif login_school and getattr(user, 'role', '') == 'school_admin':
                try:
                    managed_school = user.managed_school
                except Exception:
                    managed_school = None
                # Account for two possible School models (site_admin.SiteAdminSchool vs school.School)
                invalid_school = False
                if managed_school and login_school:
                    # If managed_school is from site_admin app, compare by slugified name
                    try:
                        from django.utils.text import slugify as _slugify
                    except Exception:
                        _slugify = slugify

                    if SiteAdminSchool is not None and isinstance(managed_school, SiteAdminSchool):
                        if _slugify(managed_school.name) != _slugify(login_school.name):
                            invalid_school = True
                    else:
                        # Default: direct model instance comparison
                        if managed_school != login_school:
                            invalid_school = True

                if invalid_school:
                    user = None
                    messages.error(request, 'Invalid credentials for this school. Please use the correct school login page or contact admin.')

        if user:
            if not user.is_active:
                messages.error(request, 'Your account has been suspended. Contact admin to restore access.')
                user = None
            else:
                school_to_check = _get_login_school_for_user(user, login_school)
                if not user.is_superuser and getattr(user, 'role', '') != 'site_admin':
                    if not getattr(user, 'school', None) and not login_school:
                        messages.error(request, 'Your account is not associated with a school. Contact admin to restore access.')
                        user = None
                    elif school_to_check and not getattr(school_to_check, 'is_active', True):
                        messages.error(request, 'This school account has been suspended. Please contact the site administrator.')
                        user = None
                    elif school_to_check and getattr(school_to_check, 'is_package_expired', lambda: False)():
                        messages.error(request, 'Your school\'s subscription has expired. Please contact the site administrator to renew your package.')
                        user = None

                if user:
                    login(request, user)
                    # If we inferred a school on the login page and the user
                    # does not yet have a `school` assigned, attach them to
                    # that school. Skip for site-level admins.
                    try:
                        if login_school and not getattr(user, 'school', None) and not user.is_superuser and getattr(user, 'role', '') != 'site_admin':
                            user.school = login_school
                            user.save(update_fields=['school'])
                    except Exception:
                        # Fail silently; do not block login on assignment errors
                        pass
                    # Role-based redirects
                    role = getattr(user, 'role', '')
                    if user.is_superuser:
                        # Superusers get the custom Josetech superadmin dashboard
                        return redirect('superadmin_dashboard')
                    if role == 'site_admin':
                        # Site admin uses the superadmin dashboard
                        return redirect('superadmin_dashboard')
                    if role == 'school_admin':
                        # School admins use the school-scoped dashboard
                        return redirect('dashboard')
                    if role == 'accounts_clerk':
                        return redirect('accounts_dashboard')
                    if role == 'teacher':
                        return redirect('/teacher/')
                    if role == 'student':
                        return redirect('/student/')
                    if role == 'hod_academics':
                        return redirect('hod_home')
                    if role == 'hod_sports':
                        return redirect('hod_home')
                    if role == 'hod_counselling':
                        return redirect('hod_home')
                    # Default fallback
                    return redirect('dashboard')
        elif not db_error:
            messages.error(request, 'Invalid credentials. Please sign in with your username and password.')
    # Provide branding context: school branding if school context, otherwise platform branding
    context = {}
    
    # If a school_id was explicitly provided or inferred, show school branding
    if login_school:
        context['school_name'] = login_school.name
        if getattr(login_school, 'logo', None):
            context['school_logo_url'] = login_school.logo.url
        else:
            context['school_logo_url'] = login_school.logo_url
        context['school_id'] = login_school.id
        context['is_school_login'] = True
    else:
        # No school context: show EduSMART platform branding
        context['is_school_login'] = False
        context['platform_name'] = 'EduSMART'
    
    if query_user:
        context['login_username'] = query_user

    try:
        context['no_superuser'] = not User.objects.filter(is_superuser=True).exists()
    except (OperationalError, ProgrammingError):
        context['no_superuser'] = False

    return render(request, 'school/index.html', context)

@csrf_protect
@ensure_csrf_cookie
def setup_superadmin(request):
    if User.objects.filter(is_superuser=True).exists():
        messages.info(request, 'A superadmin already exists. Please log in.')
        return redirect('login')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        password_confirm = request.POST.get('password_confirm', '')

        if not username or not password or not password_confirm:
            messages.error(request, 'All fields are required to create the superadmin account.')
        elif password != password_confirm:
            messages.error(request, 'Passwords do not match. Please enter the same password twice.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, 'That username is already taken. Please choose a different one.')
        else:
            try:
                user = User.objects.create_superuser(username=username, email=email or '', password=password)
                user.role = 'site_admin'
                user.save()
                messages.success(request, 'Superadmin account created successfully. You can now sign in.')
                return redirect('login')
            except Exception as exc:
                messages.error(request, f'Unable to create superadmin account: {exc}')

    return render(request, 'school/setup_superadmin.html', {
        'platform_name': 'EduSMART',
        'login_page_headline': 'Create Superadmin Account',
        'login_page_subtitle': 'Set up the first EduSMART superadmin user.',
    })

@login_required
def dashboard_view(request):
    # Redirect role-specific users to their proper dashboard pages
    if request.user.role == 'accounts_clerk':
        return redirect('accounts_dashboard')
    if request.user.role == 'teacher':
        return redirect('teacher_dashboard')
    if request.user.role == 'student':
        return redirect('student_dashboard')

    # Only site_admin and school_admin may access the admin dashboard
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        # Send non-admins to their role-appropriate dashboard
        if request.user.role == 'hod_academics':
            return redirect('hod_careers')
        if request.user.role == 'hod_sports':
            return redirect('hod_games')
        if request.user.role == 'hod_counselling':
            return redirect('hod_guidance')
        if request.user.role == 'teacher':
            return redirect('teacher_dashboard')
        if request.user.role == 'student':
            return redirect('student_dashboard')
        return redirect('/')

    # Scope dashboard counts to the current school for school admins.
    if request.user.role == 'school_admin':
        current_school = get_current_school(request)
        base_qs = User.objects.filter(school=current_school) if current_school else User.objects.none()
    else:
        base_qs = User.objects.all()

    dashboard_counts = base_qs.aggregate(
        total_users=Count('id'),
        teachers=Count('id', filter=Q(role='teacher')),
        students=Count('id', filter=Q(role='student')),
        admins=Count('id', filter=Q(role__in=['site_admin', 'school_admin'])),
    )

    return render(request, 'school/dashboard.html', {
        'dashboard_counts': dashboard_counts,
    })


@login_required
def superadmin_dashboard(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('dashboard')

    counts = {
        'total_schools': School.objects.count(),
        'total_packages': Package.objects.count(),
        'total_activation_codes': ActivationCode.objects.count(),
        'pending_registrations': PendingSchoolRegistration.objects.filter(status='pending').count(),
        'active_subscriptions': Subscription.objects.filter(active=True).count(),
        'total_users': User.objects.count(),
    }

    now = timezone.now()
    school_settings = SchoolSettings.get_current()
    expiry_days = max(school_settings.notification_expiry_days or 30, 0)

    notification_qs = Notification.objects.all().select_related('created_by').prefetch_related('recipients').order_by('-created_at')
    if expiry_days > 0:
        notification_qs = notification_qs.filter(created_at__gte=now - timedelta(days=expiry_days))

    recent_notification_rows = []
    for note in notification_qs:
        for recipient in note.recipients.all():
            recent_notification_rows.append({
                'doer': note.created_by.get_full_name() if note.created_by else 'System',
                'school': note.created_by.school.name if note.created_by and hasattr(note.created_by, 'school') and note.created_by.school else 'Platform',
                'subject': getattr(note, 'subject', note.message),
                'receiver': recipient.get_full_name() or recipient.username,
                'time': note.created_at,
            })
            if len(recent_notification_rows) >= 10:
                break
        if len(recent_notification_rows) >= 10:
            break

    activity_by_school = School.objects.annotate(
        activity_count=Count('users__notifications', distinct=True)
    ).order_by('-activity_count')[:5]

    return render(request, 'school/superadmin_dashboard.html', {
        'counts': counts,
        'recent_notifications': recent_notification_rows,
        'activity_by_school': activity_by_school,
        'expiry_days': expiry_days,
        'section': 'dashboard',
    })


@login_required
def superadmin_notifications(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    school_settings = SchoolSettings.get_current()
    expiry_days = max(school_settings.notification_expiry_days or 30, 0)
    now = timezone.now()

    notifications = Notification.objects.all().select_related('created_by').prefetch_related('recipients').order_by('-created_at')
    if expiry_days > 0:
        notifications = notifications.filter(created_at__gte=now - timedelta(days=expiry_days))

    notification_rows = []
    for note in notifications:
        for recipient in note.recipients.all():
            notification_rows.append({
                'doer': note.created_by.get_full_name() if note.created_by else 'System',
                'school': note.created_by.school.name if note.created_by and hasattr(note.created_by, 'school') and note.created_by.school else 'Platform',
                'subject': getattr(note, 'subject', note.message),
                'receiver': recipient.get_full_name() or recipient.username,
                'time': note.created_at,
            })

    return render(request, 'school/admin_notifications.html', {
        'recent_notifications': notification_rows,
        'expiry_days': expiry_days,
        'section': 'notifications',
    })


@login_required
def register_school(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    packages = Package.objects.order_by('name')
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        address = request.POST.get('address', '').strip()
        website = request.POST.get('website', '').strip()
        logo_url = request.POST.get('logo_url', '').strip()
        logo_file = request.FILES.get('logo')
        package_id = request.POST.get('package')

        if not name:
            messages.error(request, 'School name is required.')
        else:
            if not logo_url and not logo_file:
                logo_url = settings.DEFAULT_SCHOOL_LOGO_URL
            
            school = School.objects.create(
                name=name,
                email=email,
                phone=phone,
                address=address,
                website=website,
                logo=logo_file if logo_file else None,
                logo_url=logo_url,
                is_active=False,
            )
            if package_id and package_id.isdigit():
                try:
                    pkg = Package.objects.get(id=int(package_id))
                    Subscription.objects.create(
                        school=school,
                        package=pkg,
                        price=pkg.price,
                        start_date=timezone.now(),
                        end_date=timezone.now() + timezone.timedelta(days=pkg.duration_days),
                        active=False,
                        activated_by=request.user,
                    )
                except Package.DoesNotExist:
                    pass
            messages.success(request, f'School "{school.name}" has been registered successfully.')
            return redirect('admin_panel_school_list')
    return render(request, 'school/superadmin_register_school.html', {
        'packages': packages,
        'section': 'register_school',
    })


@login_required
def manage_packages(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    packages = Package.objects.order_by('created_at')
    return render(request, 'school/superadmin_packages.html', {
        'packages': packages,
        'section': 'packages',
    })


@login_required
def delete_package(request, package_id):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    package = Package.objects.filter(id=package_id).first()
    if not package:
        messages.error(request, 'Package not found.')
        return redirect('manage_packages')

    if request.method != 'POST':
        messages.error(request, 'Use the delete button to confirm package removal.')
        return redirect('manage_packages')

    package_name = package.name
    package.delete()
    messages.success(request, f'Package "{package_name}" deleted successfully.')
    return redirect('manage_packages')


@login_required
def edit_package(request, package_id=None):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    package = None
    if package_id:
        package = Package.objects.filter(id=package_id).first()
        if not package:
            messages.error(request, 'Package not found.')
            return redirect('manage_packages')

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        price = request.POST.get('price', '0').strip()
        duration_days = request.POST.get('duration_days', '365').strip()
        maintenance_fee = request.POST.get('maintenance_fee', '0').strip()
        lifetime_fee = request.POST.get('lifetime_fee', '0').strip()
        feature_items = request.POST.getlist('feature_item')
        new_feature = request.POST.get('new_feature', '').strip()
        if new_feature:
            feature_items.append(new_feature)
        description = Package.build_description_from_checked(feature_items)
        if not name:
            messages.error(request, 'Package name is required.')
        else:
            if package:
                package.name = name
                package.price = price
                package.duration_days = duration_days
                package.maintenance_fee = maintenance_fee
                package.lifetime_fee = lifetime_fee
                package.description = description
                package.save()
                messages.success(request, 'Package updated successfully.')
            else:
                Package.objects.create(
                    name=name,
                    price=price,
                    duration_days=duration_days,
                    maintenance_fee=maintenance_fee,
                    lifetime_fee=lifetime_fee,
                    description=description,
                )
                messages.success(request, 'Package created successfully.')
            return redirect('manage_packages')

    return render(request, 'school/superadmin_package_form.html', {
        'package': package,
        'section': 'packages',
    })


@login_required
def superadmin_school_list(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    status = request.GET.get('status', 'all')
    query = request.GET.get('q', '').strip()
    address_filter = request.GET.get('address', '').strip()
    package_filter = request.GET.get('package', '').strip()

    # Always exclude deleted schools from list views
    latest_subscriptions = Subscription.objects.select_related('package').order_by('-created_at')
    schools = School.objects.prefetch_related(
        Prefetch('subscriptions', queryset=latest_subscriptions)
    ).order_by('-created_at')

    if status == 'active':
        schools = schools.filter(is_active=True)
    elif status == 'inactive':
        schools = schools.filter(is_active=False)

    if query:
        schools = schools.filter(Q(name__icontains=query) | Q(email__icontains=query) | Q(phone__icontains=query))

    if address_filter:
        schools = schools.filter(address__icontains=address_filter)

    if package_filter:
        schools = schools.filter(subscriptions__package__name__icontains=package_filter)

    schools = schools.distinct()

    return render(request, 'school/superadmin_schools.html', {
        'schools': schools,
        'status': status,
        'query': query,
        'address_filter': address_filter,
        'package_filter': package_filter,
        'section': 'schools',
    })


@login_required
def superadmin_activation_codes(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    packages = Package.objects.order_by('name')
    # By default show only the latest 3 codes; allow viewing all with ?all=1
    all_flag = request.GET.get('all') == '1'
    all_codes_qs = ActivationCode.objects.select_related('package', 'used_by').order_by('-created_at')
    total_codes = all_codes_qs.count()
    if all_flag:
        recent_codes = all_codes_qs
    else:
        recent_codes = all_codes_qs[:3]

    return render(request, 'school/superadmin_activation_codes.html', {
        'packages': packages,
        'recent_codes': recent_codes,
        'show_all': all_flag,
        'total_codes': total_codes,
        'section': 'activation_codes',
    })


@login_required
def superadmin_school_detail(request, school_id):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    school = get_object_or_404(School, id=school_id)
    subscriptions = school.subscriptions.select_related('package').order_by('-created_at')
    activation_codes = ActivationCode.objects.filter(used_by=school).select_related('package').order_by('-created_at')

    return render(request, 'school/superadmin_school_detail.html', {
        'school': school,
        'subscriptions': subscriptions,
        'activation_codes': activation_codes,
        'section': 'schools',
    })


@require_POST
@login_required
def suspend_school(request, school_id):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    school = get_object_or_404(School, id=school_id)
    if not school.is_active:
        messages.warning(request, 'School is already inactive.')
    else:
        school.is_active = False
        school.save()
        messages.success(request, f'{school.name} has been suspended.')
    return redirect('superadmin_school_detail', school_id=school.id)


@require_POST
@login_required
def unsuspend_school(request, school_id):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    school = get_object_or_404(School, id=school_id)
    if school.is_active:
        messages.warning(request, 'School is already active.')
    else:
        school.is_active = True
        school.save()
        school.users.filter(is_active=False).update(is_active=True)
        messages.success(request, f'{school.name} has been reactivated.')
    return redirect('superadmin_school_detail', school_id=school.id)


@login_required
def delete_school_confirm(request, school_id):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    school = get_object_or_404(School, id=school_id)
    if request.method == 'POST':
        confirm_1 = request.POST.get('confirm_name_1', '').strip()
        confirm_2 = request.POST.get('confirm_name_2', '').strip()
        confirm_3 = request.POST.get('confirm_name_3', '').strip()

        if confirm_1 != school.name or confirm_2 != school.name or confirm_3 != school.name:
            messages.error(request, 'The confirmation names must match the school name exactly.')
            return render(request, 'school/delete_school_confirm.html', {'school': school})

        school.delete()
        messages.success(request, f'School "{school.name}" has been deleted.')
        return redirect('admin_panel_school_list')

    return render(request, 'school/delete_school_confirm.html', {'school': school})


@login_required
def superadmin_send_notification(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')

    schools = School.objects.filter(is_active=True).order_by('name')
    
    if request.method == 'POST':
        school_id = request.POST.get('school_id')
        receiver_group = request.POST.get('receiver_group', 'school_admins').strip()
        subject = request.POST.get('subject', '').strip()
        message_body = request.POST.get('message_body', '').strip()
        delivery_method = request.POST.get('delivery_method', 'email').strip().lower()
        if delivery_method not in ['email', 'sms']:
            delivery_method = 'email'

        if not school_id or not subject or not message_body:
            messages.error(request, 'School, receiver, subject, and message are all required.')
        else:
            try:
                school = School.objects.get(id=school_id)
                notification = Notification.objects.create(
                    message=message_body,
                    created_by=request.user,
                )

                if receiver_group == 'all_users':
                    recipients = list(school.users.all())
                elif receiver_group == 'teachers':
                    recipients = list(school.users.filter(role='teacher'))
                elif receiver_group == 'students':
                    recipients = list(school.users.filter(role='student'))
                elif receiver_group == 'accounts_clerks':
                    recipients = list(school.users.filter(role='accounts_clerk'))
                else:
                    recipients = list(school.users.filter(role='school_admin'))

                if not recipients:
                    recipients = [request.user]

                sent_count = 0
                failed_count = 0
                for recipient in recipients:
                    notification.recipients.add(recipient)
                    if delivery_method == 'email':
                        if recipient.email and send_email(recipient.email, subject, message_body):
                            sent_count += 1
                        else:
                            failed_count += 1
                    elif delivery_method == 'sms':
                        sms_body = f"{subject}: {message_body}"
                        recipient_phone = get_user_phone(recipient)
                        if recipient_phone and send_sms(recipient_phone, sms_body):
                            sent_count += 1
                        else:
                            failed_count += 1

                messages.success(request, f'Notification created for {school.name} successfully.')
                if sent_count:
                    messages.success(request, f'{sent_count} {delivery_method.upper()} message(s) sent.')
                if failed_count:
                    messages.warning(request, f'{failed_count} recipient(s) could not be reached via {delivery_method.upper()}.')
                return redirect('superadmin_send_notification')
            except School.DoesNotExist:
                messages.error(request, 'School not found.')
    
    return render(request, 'school/superadmin_send_notification.html', {
        'schools': schools,
        'section': 'notifications',
    })


def superadmin_settings(request):
    """Settings page for superadmin to configure system settings."""
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('superadmin_dashboard')
    
    platform_settings = PlatformSettings.get_current()

    if request.method == 'POST':
        platform_settings.support_email = request.POST.get('school_email', platform_settings.support_email).strip()
        platform_settings.support_phone = request.POST.get('school_phone', platform_settings.support_phone).strip()
        platform_settings.support_whatsapp = request.POST.get('support_whatsapp', platform_settings.support_whatsapp).strip()
        platform_settings.footer_text = request.POST.get('footer_text', platform_settings.footer_text).strip()
        expiry_days = request.POST.get('notification_expiry_days', platform_settings.notification_expiry_days)
        try:
            expiry_days = int(expiry_days)
            platform_settings.notification_expiry_days = max(expiry_days, 0)
        except (TypeError, ValueError):
            pass
        platform_settings.save()
        messages.success(request, 'Superadmin settings updated successfully.')
        return redirect('superadmin_admin_settings')
    
    return render(request, 'school/superadmin_settings.html', {
        'section': 'settings',
        'school_settings': platform_settings,
    })


def _ensure_subjects_exist():
    default_subjects = [
        'Mathematics', 'English', 'Biology', 'Physics',
        'Chemistry', 'History', 'Geography', 'Kiswahili',
        'Computer Science', 'Business Studies'
    ]
    for name in default_subjects:
        Subject.objects.get_or_create(name=name)


@login_required
def teacher_dashboard(request):
    """Simple teacher dashboard"""
    if request.user.role != 'teacher' and request.user.role != 'school_admin':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    teacher_assessments = Assessment.objects.filter(teacher=request.user).order_by('-updated_at')[:5]
    teacher_notifications = Notification.objects.filter(recipients=request.user).order_by('-created_at')[:5]
    context = {
        'teacher': request.user,
        'recent_assessments': teacher_assessments,
        'teacher_notifications': teacher_notifications,
        'section': 'dashboard',
    }
    return render(request, 'school/teacher_dashboard.html', context)


@login_required
def teacher_marks(request):
    if request.user.role != 'teacher' and request.user.role != 'school_admin':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    _ensure_subjects_exist()
    teacher_allowed_subjects = None
    if request.user.role == 'teacher':
        teacher_allowed_subjects = [s.strip() for s in request.user.get_teacher_subject_list() if s.strip()]
        if teacher_allowed_subjects:
            subject_filters = Q(pk__in=[])
            for subject_name in teacher_allowed_subjects:
                subject_filters |= Q(name__iexact=subject_name)
            subjects = Subject.objects.filter(subject_filters).order_by('name')
        else:
            subjects = Subject.objects.none()
    else:
        subjects = Subject.objects.all().order_by('name')

    student_classes = users_for_request(request).filter(role='student').values_list('class_name', flat=True).distinct().order_by('class_name')
    teacher_assessments = Assessment.objects.filter(teacher=request.user).select_related('subject').order_by('-updated_at')
    assessment_types = ['Opener exam', 'Mid-term exam', 'End-term exam']

    selected_class = request.GET.get('class_name', '').strip()
    selected_subject_id = request.GET.get('subject_id')
    if selected_subject_id:
        try:
            selected_subject_id = int(selected_subject_id)
        except (TypeError, ValueError):
            selected_subject_id = None
    selected_assessment_type = request.GET.get('assessment_type', '').strip()
    selected_subject_name = None
    if selected_subject_id:
        try:
            selected_subject_name = Subject.objects.get(id=selected_subject_id).name
        except Subject.DoesNotExist:
            selected_subject_name = None

    if request.GET.get('download_csv') == '1':
        if not selected_class or not selected_subject_id:
            messages.error(request, 'Select a class and subject before downloading the CSV template.')
            return redirect('teacher_marks')

        if request.user.role == 'teacher':
            allowed = [s.lower() for s in (request.user.get_teacher_subject_list() or [])]
            if not allowed or selected_subject_name is None:
                messages.error(request, 'You are not authorized to download a template for this subject.')
                return redirect('teacher_marks')
            if selected_subject_name.lower() not in allowed:
                messages.error(request, 'You may only download templates for subjects assigned to your account.')
                return redirect('teacher_marks')

        students = users_for_request(request).filter(role='student', class_name=selected_class).order_by('last_name', 'first_name')
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{slugify(selected_class)}_{slugify(selected_subject_name or "results")}_template.csv"'
        writer = csv.writer(response)
        writer.writerow(['admission_number', 'student_name', 'score', 'remarks', 'class_name', 'subject', 'assessment_type'])
        for student in students:
            writer.writerow([
                student.admission_number or '',
                student.get_full_name(),
                '',
                '',
                selected_class,
                selected_subject_name or '',
                selected_assessment_type or 'Class Assessment',
            ])
        return response

    show_download_modal = request.GET.get('mode') == 'download'
    show_results_table = request.GET.get('mode') == 'view' or bool(selected_class and selected_subject_id)

    context = {
        'teacher': request.user,
        'teacher_allowed_subjects': teacher_allowed_subjects,
        'subjects': subjects,
        'student_classes': student_classes,
        'teacher_assessments': teacher_assessments,
        'assessment_types': assessment_types,
        'selected_class': selected_class,
        'selected_subject_id': int(selected_subject_id) if selected_subject_id else None,
        'selected_subject_name': selected_subject_name,
        'selected_assessment_type': selected_assessment_type,
        'show_download_modal': show_download_modal,
        'show_results_table': show_results_table,
        'section': 'marks',
    }

    return render(request, 'school/teacher_marks.html', context)


@login_required
def teacher_recordmarks(request):
    if request.user.role != 'teacher' and request.user.role != 'school_admin':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    _ensure_subjects_exist()
    teacher_allowed_subjects = None
    if request.user.role == 'teacher':
        teacher_allowed_subjects = [s.strip() for s in request.user.get_teacher_subject_list() if s.strip()]
        if teacher_allowed_subjects:
            subject_filters = Q(pk__in=[])
            for subject_name in teacher_allowed_subjects:
                subject_filters |= Q(name__iexact=subject_name)
            subjects = Subject.objects.filter(subject_filters).order_by('name')
        else:
            subjects = Subject.objects.none()
    else:
        subjects = Subject.objects.all().order_by('name')
    student_classes = users_for_request(request).filter(role='student').values_list('class_name', flat=True).distinct().order_by('class_name')

    selected_class = request.GET.get('class_name', '').strip()
    selected_subject_id = request.GET.get('subject_id')
    if selected_subject_id:
        try:
            selected_subject_id = int(selected_subject_id)
        except (TypeError, ValueError):
            selected_subject_id = None
    selected_assessment_type = request.GET.get('assessment_type', '').strip()
    assessment_id = request.GET.get('assessment_id')
    selected_assessment = None
    students = []
    existing_marks = {}

    if assessment_id:
        selected_assessment = get_object_or_404(Assessment, id=assessment_id, teacher=request.user)
        selected_class = selected_assessment.class_name
        selected_subject_id = selected_assessment.subject_id
        selected_assessment_type = selected_assessment.assessment_type

    selected_subject_name = None
    if selected_class:
        students = users_for_request(request).filter(role='student', class_name=selected_class).order_by('last_name', 'first_name')

    if selected_assessment:
        for mark in selected_assessment.marks.all():
            existing_marks[mark.student_id] = mark
        selected_subject_name = selected_assessment.subject.name

    if selected_subject_id and not selected_subject_name:
        try:
            selected_subject_name = Subject.objects.get(id=selected_subject_id).name
        except Subject.DoesNotExist:
            selected_subject_name = None

    student_rows = [
        {'student': student, 'mark': existing_marks.get(student.id)}
        for student in students
    ]

    if request.GET.get('download_csv') == '1':
        if not selected_class or not selected_subject_id:
            messages.error(request, 'Select a class and subject before downloading the CSV template.')
            return redirect('teacher_marks')

        if request.user.role == 'teacher':
            allowed = [s.lower() for s in (request.user.get_teacher_subject_list() or [])]
            if not allowed or selected_subject_name is None:
                messages.error(request, 'You are not authorized to download a template for this subject.')
                return redirect('teacher_marks')
            if selected_subject_name.lower() not in allowed:
                messages.error(request, 'You may only download templates for subjects assigned to your account.')
                return redirect('teacher_marks')

        students = users_for_request(request).filter(role='student', class_name=selected_class).order_by('last_name', 'first_name')
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{slugify(selected_class)}_{slugify(selected_subject_name or "results")}_template.csv"'
        writer = csv.writer(response)
        writer.writerow(['admission_number', 'student_name', 'score', 'remarks', 'class_name', 'subject', 'assessment_type'])
        for student in students:
            writer.writerow([
                student.admission_number or '',
                student.get_full_name(),
                '',
                '',
                selected_class,
                selected_subject_name or '',
                selected_assessment_type or 'Class Assessment',
            ])
        return response

    if request.method == 'POST':
        class_name = request.POST.get('class_name', '').strip()
        subject_id = request.POST.get('subject_id')
        selected_assessment_id = request.POST.get('assessment_id')
        action = request.POST.get('action')
        assessment_type = request.POST.get('assessment_type', '').strip() or 'Class Assessment'

        if action == 'upload_csv' and (not class_name or not subject_id):
            csv_file = request.FILES.get('csv_file')
            try:
                csv_text = csv_file.read().decode('utf-8-sig') if csv_file else ''
                csv_file.seek(0)
                first_row = next(csv.DictReader(io.StringIO(csv_text)), {})
                normalized_first_row = {
                    str(key).strip().lower(): value
                    for key, value in first_row.items()
                    if key is not None
                }
                class_name = str(normalized_first_row.get('class_name', '') or '').strip()
                selected_subject_name = str(normalized_first_row.get('subject', '') or '').strip()
                assessment_type = str(normalized_first_row.get('assessment_type', '') or '').strip() or 'Class Assessment'
                subject_id = Subject.objects.filter(name__iexact=selected_subject_name).values_list('id', flat=True).first()
            except (UnicodeDecodeError, StopIteration):
                subject_id = None

        if not class_name or not subject_id:
            messages.error(request, 'Class and subject are required to record marks.')
            return redirect('teacher_marks')

        try:
            subject_id = int(subject_id)
        except (TypeError, ValueError):
            messages.error(request, 'Invalid subject selected.')
            return redirect('teacher_marks')

        subject = get_object_or_404(Subject, id=subject_id)

        if request.user.role == 'teacher':
            allowed = [s.lower() for s in (request.user.get_teacher_subject_list() or [])]
            if not allowed:
                messages.error(request, 'No subjects are assigned to your account. Contact admin to update your profile.')
                return redirect('teacher_marks')
            if subject.name.lower() not in allowed:
                messages.error(request, 'You may only record marks for subjects assigned to your account.')
                return redirect('teacher_marks')

        if action == 'upload_csv':
            csv_file = request.FILES.get('csv_file')
            if not csv_file:
                messages.error(request, 'Please choose a CSV file to upload.')
                return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")
            if not csv_file.name.lower().endswith('.csv'):
                messages.error(request, 'Only CSV files are allowed for bulk result uploads.')
                return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

            try:
                csv_text = csv_file.read().decode('utf-8-sig')
            except UnicodeDecodeError:
                messages.error(request, 'The CSV file could not be read. Please save it as UTF-8 and try again.')
                return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

            reader = csv.DictReader(io.StringIO(csv_text))
            expected_columns = ['admission_number', 'student_name', 'score']
            if reader.fieldnames is None:
                messages.error(request, 'The uploaded CSV is empty or missing a header row.')
                return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

            normalized_columns = [str(name).strip().lower() for name in reader.fieldnames]
            missing_columns = [column for column in expected_columns if column not in normalized_columns]
            if missing_columns:
                messages.error(request, 'The CSV must contain admission_number, student_name, and score columns. Remarks/comments are optional.')
                return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

            students = list(users_for_request(request).filter(role='student', class_name=class_name).order_by('last_name', 'first_name'))
            student_lookup = {str(student.admission_number).strip(): student for student in students if student.admission_number}
            rows = list(reader)
            if not rows:
                messages.error(request, 'The uploaded CSV has no learner rows to process.')
                return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

            parsed_rows = []
            seen_admission_numbers = set()
            for row_index, row in enumerate(rows, start=2):
                normalized_row = {
                    str(key).strip().lower(): value
                    for key, value in row.items()
                    if key is not None
                }
                admission_number = str(normalized_row.get('admission_number', '') or '').strip()
                provided_name = str(normalized_row.get('student_name', '') or '').strip()
                if not admission_number:
                    messages.error(request, f'Row {row_index}: admission_number is required.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")
                if admission_number in seen_admission_numbers:
                    messages.error(request, f'Row {row_index}: admission_number {admission_number} is duplicated in the CSV.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")
                seen_admission_numbers.add(admission_number)

                student = student_lookup.get(admission_number)
                if not student:
                    messages.error(request, f'Row {row_index}: admission_number {admission_number} does not belong to {class_name}.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                if provided_name and student.get_full_name().strip().lower() != provided_name.lower():
                    messages.error(request, f'Row {row_index}: student_name does not match admission_number {admission_number}.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                provided_class = str(normalized_row.get('class_name', '') or '').strip()
                if provided_class and provided_class.lower() != class_name.lower():
                    messages.error(request, f'Row {row_index}: class_name must be {class_name}.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                provided_subject = str(normalized_row.get('subject', '') or '').strip()
                if provided_subject and provided_subject.lower() != subject.name.strip().lower():
                    messages.error(request, f'Row {row_index}: subject must be {subject.name}.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                provided_assessment = str(normalized_row.get('assessment_type', '') or '').strip()
                if provided_assessment and provided_assessment.lower() != assessment_type.lower():
                    messages.error(request, f'Row {row_index}: assessment_type must be {assessment_type}.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                score_raw = str(normalized_row.get('score', '') or '').strip()
                if score_raw == '':
                    messages.error(request, f'Row {row_index}: score is required for {student.get_full_name()}.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                try:
                    score = Decimal(score_raw)
                except Exception:
                    messages.error(request, f'Row {row_index}: score for {student.get_full_name()} must be numeric.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                if score < Decimal('0') or score > Decimal('100'):
                    messages.error(request, f'Row {row_index}: score for {student.get_full_name()} must be between 0 and 100.')
                    return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}")

                remarks = str(normalized_row.get('remarks', '') or '').strip()
                comment = str(normalized_row.get('comment', '') or '').strip()
                if not remarks:
                    remarks = comment
                parsed_rows.append({'student': student, 'score': score, 'remarks': remarks})

            assessment = None
            if selected_assessment_id:
                assessment = get_object_or_404(Assessment, id=selected_assessment_id, teacher=request.user)
                if assessment.status == 'submitted':
                    messages.error(request, 'Submitted assessments cannot be edited.')
                    return redirect('teacher_marks')
            else:
                assessment = Assessment.objects.create(
                    teacher=request.user,
                    subject=subject,
                    class_name=class_name,
                    assessment_type=assessment_type,
                    status='kept'
                )

            assessment.assessment_type = assessment_type
            assessment.subject = subject
            assessment.class_name = class_name
            assessment.status = 'kept'
            assessment.save()

            with transaction.atomic():
                for item in parsed_rows:
                    StudentMark.objects.update_or_create(
                        assessment=assessment,
                        student=item['student'],
                        defaults={'score': item['score'], 'remarks': item['remarks']}
                    )

            messages.success(request, f'Bulk CSV results saved for {class_name} - {subject.name}.')
            return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}&assessment_id={assessment.id}")

        if selected_assessment_id:
            assessment = get_object_or_404(Assessment, id=selected_assessment_id, teacher=request.user)
            if assessment.status == 'submitted':
                messages.error(request, 'Submitted assessments cannot be edited.')
                return redirect('teacher_marks')
        else:
            assessment = Assessment.objects.create(
                teacher=request.user,
                subject=subject,
                class_name=class_name,
                assessment_type=assessment_type,
                status='kept'
            )

        assessment.assessment_type = assessment_type
        assessment.subject = subject
        assessment.class_name = class_name

        for student in users_for_request(request).filter(role='student', class_name=class_name):
            score_value = request.POST.get(f'score_{student.id}', '').strip() or '0'
            remarks_value = request.POST.get(f'remarks_{student.id}', '').strip()
            try:
                score = Decimal(score_value)
            except Exception:
                score = Decimal('0')

            StudentMark.objects.update_or_create(
                assessment=assessment,
                student=student,
                defaults={'score': score, 'remarks': remarks_value}
            )

        if action == 'submit':
            assessment.status = 'submitted'
            assessment.submitted_at = timezone.now()
            assessment.save()

            notification = Notification.objects.create(
                message=f'New assessment submitted for {class_name} - {subject.name} by {request.user.get_full_name()}',
                created_by=request.user
            )
            hod_users = users_for_request(request).filter(role='hod_academics')
            notification.recipients.set(hod_users)
            messages.success(request, 'Assessment submitted to HOD Academics. Editing is now locked.')
        else:
            assessment.status = 'kept'
            messages.success(request, 'Assessment saved. You can continue editing while it remains kept.')
            assessment.save()

        return redirect(f"{request.path}?class_name={class_name}&subject_id={subject.id}&assessment_id={assessment.id}")

    assessment_types = ['Opener exam', 'Mid-term exam', 'End-term exam']
    teacher_assessments = Assessment.objects.filter(teacher=request.user).select_related('subject').order_by('-updated_at')

    show_download_modal = request.GET.get('mode') == 'download'
    open_upload_modal = request.GET.get('mode') == 'upload'
    open_download_modal = request.GET.get('mode') == 'download'
    open_record_view = request.GET.get('mode') == 'record'
    open_results_view = request.GET.get('mode') == 'view'
    cards_only = not selected_class and not selected_subject_id and not open_record_view and not open_results_view
    show_results_table = open_results_view

    context = {
        'teacher': request.user,
        'subjects': subjects,
        'student_classes': student_classes,
        'selected_class': selected_class,
        'selected_subject_id': int(selected_subject_id) if selected_subject_id else None,
        'selected_subject_name': selected_subject_name,
        'selected_assessment_type': selected_assessment_type,
        'student_rows': student_rows,
        'selected_assessment': selected_assessment,
        'assessment_types': assessment_types,
        'teacher_allowed_subjects': teacher_allowed_subjects,
        'teacher_assessments': teacher_assessments,
        'section': 'marks',
        'show_download_modal': show_download_modal,
        'show_results_table': show_results_table,
        'open_upload_modal': open_upload_modal,
        'open_download_modal': open_download_modal,
        'open_record_view': open_record_view,
        'open_results_view': open_results_view,
        'cards_only': cards_only,
    }
    return render(request, 'school/teacher_marks.html', context)


@login_required
def teacher_assessments(request):
    if request.user.role != 'teacher' and request.user.role != 'school_admin':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    teacher_assessments = Assessment.objects.filter(teacher=request.user).order_by('-updated_at')
    context = {
        'teacher_assessments': teacher_assessments,
        'section': 'assessments',
    }
    return render(request, 'school/teacher_assessments.html', context)


@login_required
def teacher_assignments(request):
    if request.user.role not in ['teacher', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    school = get_current_school(request)
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        expires_raw = request.POST.get('expires_at', '').strip()
        recipient_class = request.POST.get('recipient_class', '').strip()
        instructions = request.POST.get('instructions', '').strip()
        if not title or not expires_raw or not request.FILES.get('attachment'):
            messages.error(request, 'Title, expiry time, and a file are required.')
        else:
            try:
                expires_at = datetime.fromisoformat(expires_raw)
                if timezone.is_naive(expires_at):
                    expires_at = timezone.make_aware(expires_at)
                if expires_at <= timezone.now():
                    raise ValueError
                assignment = Assignment.objects.create(
                    school=school, teacher=request.user, title=title,
                    instructions=instructions, attachment=request.FILES['attachment'],
                    recipient_class=recipient_class, expires_at=expires_at,
                )
                selected_ids = request.POST.getlist('student_ids')
                recipients = User.objects.filter(role='student', school=school)
                if recipient_class:
                    recipients = recipients.filter(class_name=recipient_class)
                if selected_ids:
                    recipients = recipients.filter(id__in=selected_ids)
                assignment.recipients.set(recipients)
                messages.success(request, f'Assignment sent to {recipients.count()} learner(s).')
                return redirect('teacher_assignments')
            except ValueError:
                messages.error(request, 'Enter a future expiry date and time.')
    assignments = Assignment.objects.filter(school=school, teacher=request.user).prefetch_related('recipients', 'opens')
    students = User.objects.filter(school=school, role='student').order_by('class_name', 'last_name', 'first_name')
    classes = students.values_list('class_name', flat=True).distinct().order_by('class_name')
    return render(request, 'school/teacher_assignments.html', {
        'assignments': assignments, 'students': students, 'classes': classes, 'section': 'assignments',
    })


@login_required
def student_assignments(request):
    if request.user.role != 'student':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    assignments = Assignment.objects.filter(
        school=request.user.school, recipients=request.user, expires_at__gt=timezone.now()
    ).select_related('teacher').order_by('-created_at')
    return render(request, 'school/student_assignments.html', {'assignments': assignments, 'section': 'assignments'})


@login_required
def student_open_assignment(request, assignment_id):
    if request.user.role != 'student':
        return redirect('dashboard')
    assignment = get_object_or_404(Assignment, id=assignment_id, school=request.user.school, recipients=request.user)
    AssignmentOpen.objects.get_or_create(assignment=assignment, student=request.user)
    if not assignment.attachment:
        return HttpResponse('This assignment has no attachment.')
    return render(request, 'school/student_assignment_preview.html', {
        'assignment': assignment,
        'attachment_url': assignment.attachment.url,
        'section': 'assignments',
    })


@login_required
def teacher_attendance(request):
    if request.user.role != 'teacher' and request.user.role != 'school_admin':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    if request.user.role == 'teacher' and not request.user.is_class_teacher:
        messages.error(request, 'Only class teachers can mark attendance.')
        return redirect('teacher_dashboard')

    class_name = request.user.class_teacher_of or ''
    if not class_name:
        messages.error(request, 'Your class teacher assignment is not set. Contact admin.')
        return redirect('teacher_dashboard')

    # Get attendance frequency settings
    settings = SchoolSettings.get_current()
    frequency = settings.attendance_frequency_per_day if settings else 1
    
    # Determine available session types based on frequency
    if frequency == 1:
        available_sessions = [('morning', 'Morning')]
    elif frequency == 2:
        available_sessions = [('morning', 'Morning'), ('afternoon', 'Afternoon')]
    else:  # frequency == 3
        available_sessions = [('morning', 'Morning'), ('midday', 'Midday'), ('afternoon', 'Afternoon')]

    # Get selected session type from query params or default to first available
    selected_session_type = request.GET.get('session_type', available_sessions[0][0])
    if selected_session_type not in [s[0] for s in available_sessions]:
        selected_session_type = available_sessions[0][0]

    students = users_for_request(request).filter(role='student', class_name=class_name).order_by('last_name', 'first_name')
    today = timezone.localdate()
    session = AttendanceSession.objects.filter(
        school=request.user.school,
        teacher=request.user,
        class_name=class_name,
        date=today,
        session_type=selected_session_type
    ).first()

    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        session_type = request.POST.get('session_type', selected_session_type)
        
        if not session:
            session = AttendanceSession.objects.create(
                school=request.user.school,
                teacher=request.user,
                class_name=class_name,
                date=today,
                session_type=session_type,
                status='draft'
            )

        for student in students:
            student_status = request.POST.get(f'status_{student.id}', 'absent')
            if student_status not in ['present', 'absent']:
                student_status = 'absent'
            AttendanceRecord.objects.update_or_create(
                session=session,
                student=student,
                defaults={'status': student_status}
            )

        if action == 'submit':
            session.status = 'submitted'
            session.submitted_at = timezone.now()
            session.save()
            school_admins = User.objects.filter(role='school_admin', school=request.user.school)
            if school_admins.exists():
                notification = Notification.objects.create(
                    message=f'Attendance for {class_name} ({session.get_session_type_display()}) submitted by {request.user.get_full_name()}.',
                    created_by=request.user
                )
                notification.recipients.set(school_admins)
            messages.success(request, f'Attendance for {session.get_session_type_display()} submitted to your school admin.')
        else:
            session.status = 'draft'
            session.save()
            messages.success(request, f'Attendance for {session.get_session_type_display()} saved as draft.')
        return redirect('teacher_attendance')

    if session:
        existing_records = {record.student_id: record for record in session.records.all()}
    else:
        existing_records = {}

    student_rows = [
        {'student': student, 'record': existing_records.get(student.id)}
        for student in students
    ]

    session_history = AttendanceSession.objects.filter(
        school=request.user.school,
        teacher=request.user,
        class_name=class_name
    ).order_by('-date')[:10]

    # Get today's sessions for this class
    today_sessions = AttendanceSession.objects.filter(
        school=request.user.school,
        teacher=request.user,
        class_name=class_name,
        date=today
    ).all()

    # Check if all prescribed sessions for today have been submitted
    submitted_session_types = set(
        s.session_type for s in today_sessions.filter(status='submitted')
    )
    required_session_types = set(s[0] for s in available_sessions)
    all_sessions_submitted = submitted_session_types == required_session_types

    context = {
        'teacher': request.user,
        'students': students,
        'class_name': class_name,
        'today': today,
        'session': session,
        'student_rows': student_rows,
        'session_history': session_history,
        'available_sessions': available_sessions,
        'selected_session_type': selected_session_type,
        'today_sessions': today_sessions,
        'frequency': frequency,
        'all_sessions_submitted': all_sessions_submitted,
        'section': 'attendance',
    }
    return render(request, 'school/teacher_attendance.html', context)


@login_required
def teacher_attendance_session(request, session_id):
    session = get_object_or_404(AttendanceSession, id=session_id, school=request.user.school)
    if request.user.role == 'teacher' and session.teacher != request.user:
        messages.error(request, 'Access denied')
        return redirect('teacher_dashboard')

    records = session.records.select_related('student').order_by('student__last_name', 'student__first_name')
    context = {
        'session': session,
        'records': records,
        'section': 'attendance',
    }
    return render(request, 'school/teacher_attendance_session.html', context)


@login_required
def school_admin_attendance(request):
    """School admin view to see submitted attendance by class teachers."""
    if request.user.role != 'school_admin' and request.user.role != 'site_admin':
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if request.user.role == 'school_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    # Check if user wants to see all data or just current week
    show_all = request.GET.get('show_all') == 'true'
    
    # Calculate current week date range
    today = timezone.localdate()
    start_of_week = today - timedelta(days=today.weekday())  # Monday
    end_of_week = start_of_week + timedelta(days=6)  # Sunday

    # Get all registered classes for the school
    if current_school:
        school_classes = SchoolClass.objects.filter(school=current_school).order_by('name')
    else:
        school_classes = SchoolClass.objects.filter(school__isnull=True).order_by('name')

    # Get submitted attendance sessions grouped by class
    class_attendance_data = []
    for school_class in school_classes:
        sessions_query = AttendanceSession.objects.filter(
            school=current_school,
            class_name=school_class.name,
            status='submitted'
        )
        
        # Filter by current week unless show_all is True
        if not show_all:
            sessions_query = sessions_query.filter(date__range=[start_of_week, end_of_week])
        
        sessions = sessions_query.order_by('-date', '-submitted_at')

        if sessions.exists():
            latest_session = sessions.first()
            total_sessions = sessions.count()
            
            # Group sessions by date to show multiple sessions per day
            sessions_by_date = {}
            for session in sessions:
                date_str = session.date.strftime('%Y-%m-%d')
                if date_str not in sessions_by_date:
                    sessions_by_date[date_str] = []
                sessions_by_date[date_str].append(session)
            
            class_attendance_data.append({
                'class_name': school_class.name,
                'latest_date': latest_session.date,
                'latest_submitted_at': latest_session.submitted_at,
                'total_submissions': total_sessions,
                'sessions': sessions,
                'sessions_by_date': sessions_by_date
            })

    context = {
        'class_attendance_data': class_attendance_data,
        'section': 'attendance',
        'show_all': show_all,
        'start_of_week': start_of_week,
        'end_of_week': end_of_week,
    }
    return render(request, 'school/school_admin_attendance.html', context)


@login_required
def school_admin_class_attendance_detail(request, class_name):
    """School admin view to see detailed attendance for a specific class."""
    if request.user.role != 'school_admin' and request.user.role != 'site_admin':
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if request.user.role == 'school_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    # Get all attendance sessions for this class
    sessions = AttendanceSession.objects.filter(
        school=current_school,
        class_name=class_name,
        status='submitted'
    ).order_by('-date', '-submitted_at')

    # Group sessions by date for better display
    sessions_by_date = {}
    for session in sessions:
        date_str = session.date.strftime('%Y-%m-%d')
        if date_str not in sessions_by_date:
            sessions_by_date[date_str] = []
        sessions_by_date[date_str].append(session)

    # Calculate attendance summary for each session
    session_data = []
    total_present = 0
    total_absent = 0
    
    for session in sessions:
        records = AttendanceRecord.objects.filter(session=session)
        present_count = records.filter(status='present').count()
        absent_count = records.filter(status='absent').count()
        total_count = records.count()
        
        # Accumulate totals
        total_present += present_count
        total_absent += absent_count
        
        # Get absentees and presentees lists
        absentees = records.filter(status='absent').select_related('student')
        presentees = records.filter(status='present').select_related('student')
        
        session_data.append({
            'session': session,
            'present_count': present_count,
            'absent_count': absent_count,
            'total_count': total_count,
            'absentees': absentees,
            'presentees': presentees
        })

    context = {
        'class_name': class_name,
        'session_data': session_data,
        'sessions_by_date': sessions_by_date,
        'total_present': total_present,
        'total_absent': total_absent,
        'section': 'attendance',
    }
    return render(request, 'school/school_admin_class_attendance_detail.html', context)


@login_required
def school_admin_attendance_settings(request):
    """School admin view to configure attendance settings."""
    if request.user.role != 'school_admin' and request.user.role != 'site_admin':
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if request.user.role == 'school_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    settings = SchoolSettings.get_current()

    if request.method == 'POST':
        attendance_frequency = request.POST.get('attendance_frequency_per_day')
        if attendance_frequency:
            try:
                frequency = int(attendance_frequency)
                if frequency in [1, 2, 3]:
                    settings.attendance_frequency_per_day = frequency
                    settings.save()
                    messages.success(request, 'Attendance settings updated successfully.')
                else:
                    messages.error(request, 'Attendance frequency must be 1, 2, or 3.')
            except ValueError:
                messages.error(request, 'Invalid attendance frequency value.')

    context = {
        'settings': settings,
        'section': 'attendance',
    }
    return render(request, 'school/school_admin_attendance_settings.html', context)


@login_required
def hod_careers(request):
    """HOD - Academics landing page (Careers)."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    student_classes = users_for_request(request).filter(role='student').values_list('class_name', flat=True).distinct().order_by('class_name')
    subjects = Subject.objects.all().order_by('name')
    students = users_for_request(request).filter(role='student').order_by('class_name', 'last_name', 'first_name')
    teachers = users_for_request(request).filter(role='teacher').order_by('last_name', 'first_name')

    selected_class = request.GET.get('class_name', '').strip()
    selected_student_id = request.GET.get('student_id', '').strip()
    selected_subject_id = request.GET.get('subject_id', '').strip()

    if selected_class:
        students = students.filter(class_name=selected_class)

    submitted_assessments = Assessment.objects.filter(status='submitted', sent_to_students=False).order_by('-submitted_at')
    student_marks = StudentMark.objects.filter(assessment__status='submitted').select_related(
        'student', 'assessment__subject', 'assessment__teacher', 'assessment'
    ).order_by('student__class_name', 'student__last_name', 'assessment__subject__name')

    # All marks for comprehensive filtering
    all_marks = StudentMark.objects.filter(assessment__status='submitted').select_related(
        'student', 'assessment__subject', 'assessment__teacher', 'assessment'
    ).order_by('student__class_name', 'student__last_name', 'assessment__subject__name')

    if selected_class:
        student_marks = student_marks.filter(student__class_name=selected_class)
        all_marks = all_marks.filter(student__class_name=selected_class)
    if selected_student_id:
        student_marks = student_marks.filter(student__id=selected_student_id)
        all_marks = all_marks.filter(student__id=selected_student_id)
    if selected_subject_id:
        student_marks = student_marks.filter(assessment__subject_id=selected_subject_id)
        all_marks = all_marks.filter(assessment__subject_id=selected_subject_id)

    student_summary = None
    if selected_student_id:
        student = users_for_request(request).filter(id=selected_student_id, role='student').first()
        if student:
            student_marks_for_student = student_marks.filter(student=student)
            total_score = sum((mark.score for mark in student_marks_for_student), Decimal('0'))
            count = student_marks_for_student.count()
            average_score = round((total_score / count), 2) if count else None
            student_summary = {
                'student': student,
                'average_score': average_score,
                'subject_count': count,
                'class_name': student.class_name,
            }

    context = {
        'user': request.user,
        'submitted_assessments': submitted_assessments,
        'student_marks': student_marks,
        'all_marks': all_marks,
        'student_classes': student_classes,
        'students': students,
        'subjects': subjects,
        'teachers': teachers,
        'selected_class': selected_class,
        'selected_student_id': int(selected_student_id) if selected_student_id else None,
        'selected_subject_id': int(selected_subject_id) if selected_subject_id else None,
        'student_summary': student_summary,
        'section': 'hod_careers',
    }
    return render(request, 'school/hod/careers.html', context)


@login_required
def hod_bulk_print(request):
    """Display a printable list of learners with subject submission summaries and per-student report popup details."""
    if request.user.role not in ['hod_academics', 'site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    students = users_for_request(request).filter(role='student').order_by(
        'class_name', 'last_name', 'first_name'
    )
    class_options = sorted({student.class_name for student in students if student.class_name})
    pathway_options = sorted({student.pathway for student in students if student.pathway})

    student_rows = []
    for student in students:
        marks = StudentMark.objects.filter(
            student=student,
            assessment__status='submitted'
        ).select_related(
            'assessment__subject',
            'assessment__teacher'
        ).order_by('assessment__subject__name', '-assessment__submitted_at')

        subject_names = []
        subject_lookups = []
        total_score = Decimal('0')
        for mark in marks:
            total_score += mark.score
            subject_name = mark.assessment.subject.name
            if subject_name not in subject_names:
                subject_names.append(subject_name)
            subject_lookups.append({
                'subject': subject_name,
                'assessment_type': mark.assessment.assessment_type or '',
                'teacher': mark.assessment.teacher.get_full_name() if mark.assessment.teacher else '',
                'score': mark.score if mark.score is not None else '',
                'remarks': mark.remarks or '',
                'submitted_at': mark.assessment.submitted_at,
            })

        average_score = round((total_score / len(marks)), 2) if marks else None
        student_rows.append({
            'student': student,
            'class_name': student.class_name or 'Not set',
            'pathway': student.pathway or '',
            'subjects_submitted': ', '.join(subject_names) if subject_names else 'No submitted subjects',
            'subject_count': len(subject_names),
            'submitted_mark_count': len(subject_lookups),
            'average_score': average_score,
            'report_items': subject_lookups,
        })

    return render(request, 'school/hod/bulk_print.html', {
        'students': students,
        'student_rows': student_rows,
        'class_options': class_options,
        'pathway_options': pathway_options,
        'section': 'hod_careers',
    })


@login_required
def hod_home(request):
    """HOD landing page where the HOD chooses careers, games, or guidance."""
    if request.user.role not in ['hod_academics', 'hod_sports', 'hod_counselling', 'site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    return render(request, 'school/hod/hod_home.html', {
        'user': request.user,
        'section': 'hod_home',
    })


@login_required
def hod_assessment_detail(request, assessment_id):
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    assessment = get_object_or_404(Assessment, id=assessment_id, status='submitted', sent_to_students=False)
    student_rows = [
        {
            'student': mark.student,
            'score': mark.score,
            'remarks': mark.remarks,
        }
        for mark in assessment.marks.select_related('student').order_by('student__last_name', 'student__first_name')
    ]

    # Calculate statistics
    scores = [row['score'] for row in student_rows if row['score'] is not None]
    average_score = round(sum(scores) / len(scores), 1) if scores else None
    highest_score = max(scores) if scores else None
    lowest_score = min(scores) if scores else None

    context = {
        'user': request.user,
        'assessment': assessment,
        'student_rows': student_rows,
        'average_score': average_score,
        'highest_score': highest_score,
        'lowest_score': lowest_score,
    }
    return render(request, 'school/hod/assessment_detail.html', context)


@login_required
def hod_send_results_to_students(request, assessment_id):
    """Allow HOD to approve and send assessment results to students."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    assessment = get_object_or_404(Assessment, id=assessment_id, status='submitted', sent_to_students=False)
    
    if request.method == 'POST':
        assessment.sent_to_students = True
        assessment.sent_to_students_at = timezone.now()
        assessment.save()
        
        # Create notification for students
        affected_students = assessment.marks.values_list('student', flat=True).distinct()
        for student_id in affected_students:
            notification = Notification.objects.create(
                created_by=request.user,
                message=f'Your {assessment.subject.name} results ({assessment.assessment_type}) are now available. Check your academics section.'
            )
            notification.recipients.add(student_id)
        
        messages.success(request, f'Results for {assessment.subject.name} have been sent to students.')
        return redirect('hod_careers')
    
    return redirect('hod_assessment_detail', assessment_id=assessment_id)


@login_required
def hod_games(request):
    """HOD - Sports landing page (Games)."""
    if request.user.role != 'hod_sports' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. You are not authorized to view Games.')
        return redirect(request.META.get('HTTP_REFERER', 'hod_home'))
    return render(request, 'school/hod/games.html', {
        'user': request.user,
        'section': 'hod_games',
    })


@login_required
def hod_guidance(request):
    """HOD - Counselling landing page (Guidance)."""
    if request.user.role != 'hod_counselling' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. You are not authorized to view Guidance & Counselling.')
        return redirect(request.META.get('HTTP_REFERER', 'hod_home'))
    return render(request, 'school/hod/guidance.html', {
        'user': request.user,
        'section': 'hod_guidance',
    })


@login_required
def hod_actions(request):
    """HOD Academics action panel - send transcripts, notifications, etc."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')
    
    student_classes = users_for_request(request).filter(role='student').values_list('class_name', flat=True).distinct().order_by('class_name')
    students = users_for_request(request).filter(role='student').order_by('class_name', 'last_name', 'first_name')
    
    context = {
        'user': request.user,
        'student_classes': student_classes,
        'students': students,
        'section': 'hod_actions',
    }
    return render(request, 'school/hod/hod_actions.html', context)


@login_required
def hod_send_transcripts(request):
    """Send transcripts to students."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    if request.method == 'POST':
        class_name = request.POST.get('class_name', '').strip()
        student_id = request.POST.get('student_id', '').strip()
        email_copy = request.POST.get('email_copy') == 'on'

        def send_student_transcript(student):
            context = build_student_academic_context(student)
            context.update({'document_title': 'Academic Transcript'})
            transcript_html = render_to_string('school/hod/transcript_document.html', context)
            subject = f"Academic Transcript for {student.get_full_name()}"

            Notification.objects.create(
                message=f"Your academic transcript has been issued by the HOD Academics. Please check your email or the student portal.",
                created_by=request.user
            ).recipients.add(student)

            if email_copy and student.email:
                send_academic_email(
                    student,
                    subject,
                    transcript_html,
                    attachment_name=f"{student.admission_number or student.username}_transcript.html"
                )

        if student_id:
            student = get_object_or_404(User, id=student_id, role='student')
            send_student_transcript(student)
            messages.success(request, f'Academic transcript sent to {student.get_full_name()}')
        elif class_name:
            students = users_for_request(request).filter(role='student', class_name=class_name)
            if not students.exists():
                messages.error(request, f'No students found in {class_name}.')
                return redirect('hod_actions')
            for student in students:
                send_student_transcript(student)
            messages.success(request, f'Academic transcripts sent to students in {class_name}.')
        else:
            students = users_for_request(request).filter(role='student')
            for student in students:
                send_student_transcript(student)
            messages.success(request, 'Academic transcripts sent to all students.')

        return redirect('hod_actions')

    return redirect('hod_actions')


@login_required
def hod_send_notification(request):
    """Send notifications to students."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')
    
    if request.method == 'POST':
        recipient_type = request.POST.get('recipient_type', '').strip()
        delivery_method = request.POST.get('delivery_method', 'email').strip().lower()
        if delivery_method not in ['email', 'sms']:
            delivery_method = 'email'
        message_text = request.POST.get('message', '').strip()
        
        if not message_text:
            messages.error(request, 'Message cannot be empty.')
            return redirect('hod_actions')
        
        if recipient_type == 'all_students':
            recipients = users_for_request(request).filter(role='student')
            desc = 'all students'
        elif recipient_type == 'class':
            class_name = request.POST.get('class_name', '').strip()
            recipients = users_for_request(request).filter(role='student', class_name=class_name)
            desc = f'students in {class_name}'
        elif recipient_type == 'individual':
            student_id = request.POST.get('student_id', '').strip()
            recipients = users_for_request(request).filter(id=student_id, role='student')
            desc = recipients.first().get_full_name() if recipients.exists() else 'student'
        else:
            messages.error(request, 'Invalid recipient type.')
            return redirect('hod_actions')
        
        sent_count = 0
        failed_count = 0
        for recipient in recipients:
            notification = Notification.objects.create(
                message=message_text,
                created_by=request.user,
            )
            notification.recipients.add(recipient)
            if delivery_method == 'email':
                if recipient.email and send_email(recipient.email, 'School Notification', message_text):
                    sent_count += 1
                else:
                    failed_count += 1
            elif delivery_method == 'sms':
                recipient_phone = get_user_phone(recipient)
                if recipient_phone and send_sms(recipient_phone, message_text):
                    sent_count += 1
                else:
                    failed_count += 1

        messages.success(request, f'Notification sent to {desc}')
        if sent_count:
            messages.success(request, f'{sent_count} {delivery_method.upper()} message(s) sent.')
        if failed_count:
            messages.warning(request, f'{failed_count} recipient(s) could not be reached via {delivery_method.upper()}.')
        return redirect('hod_actions')
    
    return redirect('hod_actions')


@login_required
def hod_generate_report(request):
    """Generate academic reports and issue them to individual students, classes, or all students."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('hod_actions')

    class_name = request.POST.get('class_name', '').strip()
    student_id = request.POST.get('student_id', '').strip()
    send_copy = request.POST.get('send_copy') == 'on'

    def process_student(student):
        context = build_student_academic_context(student)
        context.update({'document_title': 'Academic Performance Report'})
        report_html = render_to_string('school/hod/student_report.html', context)

        notification = Notification.objects.create(
            message=f"Your academic report has been issued by HOD Academics. Please check your student portal or email for full details.",
            created_by=request.user
        )
        notification.recipients.add(student)

        if send_copy and student.email:
            send_academic_email(
                student,
                f"Academic Performance Report for {student.get_full_name()}",
                report_html,
                attachment_name=f"{student.admission_number or student.username}_academic_report.html"
            )
        return report_html

    if student_id:
        student = get_object_or_404(User, id=student_id, role='student')
        report_html = process_student(student)
        messages.success(request, f'Report generated and issued to {student.get_full_name()}.')
        response = HttpResponse(report_html, content_type='text/html')
        response['Content-Disposition'] = f'attachment; filename="{student.admission_number or student.username}_academic_report.html"'
        return response

    if class_name:
        students = users_for_request(request).filter(role='student', class_name=class_name)
        if not students.exists():
            messages.error(request, f'No students found in {class_name}.')
            return redirect('hod_actions')
        for student in students:
            process_student(student)
        messages.success(request, f'Academic reports generated and issued to students in {class_name}.')
        return redirect('hod_actions')

    students = users_for_request(request).filter(role='student')
    if not students.exists():
        messages.error(request, 'No student records are available to generate reports.')
        return redirect('hod_actions')

    for student in students:
        process_student(student)
    messages.success(request, 'Academic reports generated and issued to all students.')
    return redirect('hod_actions')


@login_required
def hod_class_analytics(request):
    """Display class-wide analytics and performance data."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    class_name = request.GET.get('class_name', '').strip()
    student_classes = users_for_request(request).filter(role='student').values_list('class_name', flat=True).distinct().order_by('class_name')

    if not class_name:
        context = {
            'student_classes': student_classes,
            'section': 'class_analytics',
        }
        return render(request, 'school/hod/class_select.html', context)

    students = users_for_request(request).filter(role='student', class_name=class_name)
    if not students.exists():
        messages.error(request, f'No students found in {class_name}.')
        return redirect('hod_actions')

    class_data = []
    class_total = Decimal('0')
    class_count = 0

    for student in students:
        marks = StudentMark.objects.filter(
            student=student,
            assessment__status='submitted'
        )
        student_total = sum([m.score for m in marks])
        student_avg = (student_total / marks.count()) if marks.exists() else 0
        class_data.append({
            'student_name': student.get_full_name(),
            'admission': student.admission_number,
            'average': round(student_avg, 2),
            'marks_count': marks.count(),
        })
        class_total += student_avg if marks.exists() else 0
        class_count += 1

    class_average = round(class_total / class_count, 2) if class_count else 0
    highest_avg = max([s['average'] for s in class_data], default=0)
    lowest_avg = min([s['average'] for s in class_data], default=0)

    context = {
        'class_name': class_name,
        'student_classes': student_classes,
        'class_data': class_data,
        'class_average': class_average,
        'highest_average': highest_avg,
        'lowest_average': lowest_avg,
        'total_students': class_count,
        'section': 'class_analytics',
    }
    return render(request, 'school/hod/class_analytics.html', context)


@login_required
def hod_class_merit(request):
    """Display class merit list showing student rankings based on performance."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    class_name = request.GET.get('class_name', '').strip()
    current_school = get_current_school(request)
    student_classes = User.objects.filter(role='student')
    if request.user.role != 'site_admin' and current_school:
        student_classes = student_classes.filter(school=current_school)
    student_classes = student_classes.values_list('class_name', flat=True).distinct().order_by('class_name')

    if not class_name:
        context = {
            'student_classes': student_classes,
            'section': 'class_merit',
        }
        return render(request, 'school/hod/class_select.html', context)

    students = users_for_request(request).filter(role='student', class_name=class_name)
    if not students.exists():
        messages.error(request, f'No students found in {class_name}.')
        return redirect('hod_actions')

    merit_list = []

    for student in students:
        marks = StudentMark.objects.filter(
            student=student,
            assessment__status='submitted'
        )
        if marks.exists():
            student_total = sum([m.score for m in marks])
            student_avg = student_total / marks.count()
            merit_list.append({
                'name': student.get_full_name(),
                'admission': student.admission_number,
                'average': round(student_avg, 2),
                'total_marks': round(student_total, 2),
                'subjects_taken': marks.count(),
            })

    merit_list.sort(key=lambda x: x['average'], reverse=True)
    for idx, entry in enumerate(merit_list, 1):
        entry['position'] = idx

    lowest_average = merit_list[-1]['average'] if merit_list else 0
    highest_average = merit_list[0]['average'] if merit_list else 0

    context = {
        'class_name': class_name,
        'student_classes': student_classes,
        'merit_list': merit_list,
        'total_students': len(merit_list),
        'lowest_average': lowest_average,
        'highest_average': highest_average,
        'section': 'class_merit',
    }
    return render(request, 'school/hod/class_merit.html', context)


@login_required
def student_dashboard(request):
    """Student dashboard overview."""
    if request.user.role != 'student':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    balance, _ = StudentBalance.objects.get_or_create(student=request.user)
    invoices = Invoice.objects.filter(student=request.user).order_by('-issue_date')
    payments = Payment.objects.filter(student=request.user).order_by('-payment_date')
    notifications = Notification.objects.filter(recipients=request.user).order_by('-created_at')[:5]
    # Compute canonical amounts from invoices and payments to avoid drift
    total_invoices = invoices.aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0')
    total_paid = payments.aggregate(Sum('amount'))['amount__sum'] or Decimal('0')
    computed_due = total_invoices - total_paid
    school_settings = SchoolSettings.get_current()
    frequency = school_settings.attendance_frequency_per_day if school_settings else 1
    session_types = ['morning'] if frequency == 1 else ['morning', 'afternoon'] if frequency == 2 else ['morning', 'midday', 'afternoon']
    today_sessions = AttendanceSession.objects.filter(
        school=request.user.school,
        class_name=request.user.class_name,
        date=timezone.localdate(),
        status='submitted',
    ).prefetch_related('records')
    sessions_by_type = {session.session_type: session for session in today_sessions}
    attendance_today = []
    for session_type in session_types:
        session = sessions_by_type.get(session_type)
        record = session.records.filter(student=request.user).first() if session else None
        attendance_today.append({
            'label': dict(AttendanceSession.SESSION_TYPES).get(session_type, session_type.title()),
            'status': record.get_status_display() if record else ('Not submitted' if not session else 'Not recorded'),
            'is_present': bool(record and record.status == 'present'),
        })
    submitted_attendance = [item for item in attendance_today if item['status'] in ['Present', 'Absent']]
    if not submitted_attendance:
        attendance_summary = 'Not submitted'
    elif any(item['status'] == 'Absent' for item in submitted_attendance):
        attendance_summary = 'Absent'
    elif len(submitted_attendance) == len(attendance_today):
        attendance_summary = 'Present'
    else:
        attendance_summary = 'Partially submitted'

    context = {
        'student': request.user,
        'balance': balance,
        'invoices': invoices,
        'payments': payments,
        'notifications': notifications,
        'section': 'dashboard',
        'total_invoices': total_invoices,
        'total_paid': total_paid,
        'computed_due': computed_due,
        'attendance_today': attendance_today,
        'attendance_summary': attendance_summary,
        'today': timezone.localdate(),
    }
    return render(request, 'school/student_dashboard.html', context)

@login_required
def student_view_report(request):
    """Allow students to view and download their academic report as HTML."""
    if request.user.role != 'student':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    selected_term = request.GET.get('term')
    selected_assessment_type = request.GET.get('assessment_type', '').strip()

    if not selected_term or not selected_assessment_type:
        return HttpResponse('Select a term and assessment type to view your report.', content_type='text/plain', status=400)

    released = StudentMark.objects.filter(
        student=request.user,
        assessment__status='submitted',
        assessment__sent_to_students=True,
        assessment__assessment_type=selected_assessment_type,
    ).exists()
    if not released:
        return HttpResponse('This report has not yet been sent to you by the HOD Academics.', content_type='text/plain', status=403)

    context = build_student_academic_context(request.user)
    context.update({
        'document_title': 'My Academic Report',
        'report_term': selected_term,
        'report_assessment_type': selected_assessment_type,
        'report_label': f'{selected_term} {selected_assessment_type}',
    })
    report_html = render_to_string('school/hod/student_report.html', context)
    
    response = HttpResponse(report_html, content_type='text/html')
    safe_assessment_type = selected_assessment_type.replace(' ', '_')
    response['Content-Disposition'] = f'inline; filename="{request.user.admission_number or request.user.username}_report_{selected_term.replace(" ", "_")}_{safe_assessment_type}.html"'
    return response


@login_required
def student_academics(request):
    if request.user.role != 'student':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    school_settings = SchoolSettings.get_current()
    selected_term = request.GET.get('term', school_settings.current_term or 'Term 2')
    selected_assessment_type = request.GET.get('assessment_type', '')
    current_school = get_current_school(request)
    class_options = User.objects.filter(role='student')
    if request.user.role != 'site_admin' and current_school:
        class_options = class_options.filter(school=current_school)
    class_options = class_options.values_list('class_name', flat=True).distinct().order_by('class_name')
    student_class = request.GET.get('class', request.user.class_name or '')
    assessment_types = ['Opener exam', 'Mid-term exam', 'End-term exam']

    student_marks = StudentMark.objects.filter(
        student=request.user,
        assessment__status='submitted',
        assessment__sent_to_students=True
    ).select_related('assessment__subject', 'assessment__teacher', 'assessment')

    subjects = []
    total_score = Decimal('0')
    count = 0

    for mark in student_marks:
        # Filter by assessment type if selected
        if selected_assessment_type and mark.assessment.assessment_type != selected_assessment_type:
            continue
        
        subjects.append({
            'name': mark.assessment.subject.name,
            'teacher_name': mark.assessment.teacher.get_full_name(),
            'grade': f"{mark.score}",
            'comment': mark.remarks or 'No comment',
            'assessment_type': mark.assessment.assessment_type,
        })
        total_score += mark.score
        count += 1

    average_score = round((total_score / count), 2) if count else None

    context = {
        'student': request.user,
        'section': 'academics',
        'subjects': subjects,
        'average_score': average_score,
        'subject_count': count,
        'selected_term': selected_term,
        'selected_assessment_type': selected_assessment_type,
        'student_class': student_class,
        'class_options': class_options,
        'assessment_types': assessment_types,
    }
    return render(request, 'school/student_academics.html', context)

@login_required
def student_invoices(request):
    if request.user.role != 'student':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    balance, _ = StudentBalance.objects.get_or_create(student=request.user)
    invoices = Invoice.objects.filter(student=request.user).prefetch_related('payments__recorded_by').order_by('-issue_date')
    total_invoices = invoices.aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0')
    total_paid = Payment.objects.filter(student=request.user).aggregate(Sum('amount'))['amount__sum'] or Decimal('0')
    computed_due = total_invoices - total_paid

    context = {
        'student': request.user,
        'balance': balance,
        'invoices': invoices,
        'section': 'invoices',
        'total_invoices': total_invoices,
        'total_paid': total_paid,
        'computed_due': computed_due,
    }
    return render(request, 'school/student_invoices.html', context)

@login_required
def student_pay_invoice(request, invoice_id):
    if request.user.role != 'student':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    invoice = get_object_or_404(Invoice, id=invoice_id, student=request.user)
    remaining = invoice.get_remaining_balance()

    if request.method == 'POST':
        try:
            amount = Decimal(request.POST.get('amount', '0') or '0')
        except Exception:
            messages.error(request, 'Enter a valid payment amount.')
            return redirect('student_pay_invoice', invoice_id=invoice.id)

        payment_method = request.POST.get('payment_method', 'mpesa').strip() or 'mpesa'
        payer_name = request.POST.get('payer_name', request.user.get_full_name()).strip() or request.user.get_full_name()
        phone_number = request.POST.get('phone_number', '').strip()
        reference_number = request.POST.get('reference_number', '').strip()

        if amount <= 0:
            messages.error(request, 'Payment amount must be greater than zero.')
            return redirect('student_pay_invoice', invoice_id=invoice.id)

        receipt_number = f"RCPT-{invoice.invoice_number}-{timezone.now().strftime('%Y%m%d%H%M%S')}"
        Payment.objects.create(
            invoice=invoice,
            student=request.user,
            amount=amount,
            payment_method=payment_method,
            payer_name=payer_name,
            phone_number=phone_number,
            reference_number=reference_number,
            receipt_number=receipt_number,
            recorded_by=request.user,
        )

        invoice.amount_paid += amount
        if invoice.amount_paid > invoice.total_amount:
            invoice.status = 'overpay'
        elif invoice.amount_paid == invoice.total_amount:
            invoice.status = 'paid'
        else:
            invoice.status = 'partial'
        invoice.save()

        balance, _ = StudentBalance.objects.get_or_create(student=request.user)
        balance.total_paid += amount
        balance.amount_due -= amount
        balance.last_payment_date = timezone.now()
        balance.save()

        messages.success(request, f'Payment of Ksh {amount} recorded successfully.')
        return redirect('student_invoices')

    mpesa_enabled = bool(
        settings.MPESA_CONSUMER_KEY and
        settings.MPESA_CONSUMER_SECRET and
        settings.MPESA_PASSKEY and
        settings.MPESA_CALLBACK_URL
    )

    context = {
        'student': request.user,
        'invoice': invoice,
        'remaining': remaining,
        'section': 'invoices',
        'mpesa_enabled': mpesa_enabled,
        'brightpay_checkout_url': f"/payments/brightpay/checkout/?invoice_id={invoice.id}",
    }
    return render(request, 'school/student_pay_invoice.html', context)


@login_required
def brightpay_checkout_for_invoice(request):
    """Display the BrightPay checkout prefilled for a specific invoice."""
    invoice_id = request.GET.get('invoice_id')
    if not invoice_id:
        messages.error(request, 'Invoice id required')
        return redirect('student_invoices')

    invoice = get_object_or_404(Invoice, id=invoice_id, student=request.user)
    remaining = invoice.get_remaining_balance()

    context = {
        'invoice': invoice,
        'amount': remaining,
        'phone_prefill': request.user.phone_number if hasattr(request.user, 'phone_number') else '',
    }
    return render(request, 'school/brightpay_checkout.html', context)

@login_required
def student_payments(request):
    if request.user.role != 'student':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    payments = Payment.objects.filter(student=request.user).order_by('-payment_date')

    school_settings = SchoolSettings.get_current()
    context = {
        'student': request.user,
        'payments': payments,
        'section': 'payments',
        'payment_receipts_enabled': school_settings.payment_receipts_enabled,
    }
    return render(request, 'school/student_payments.html', context)

@login_required
def logout_view(request):
    logout(request)
    return redirect('login')

@login_required
def load_module(request, module):
    context = {'module': module}
    return render(request, f'school/modules/{module}.html', context)

@login_required
def student_financial_summary(request):
    """API endpoint to get student financial summary"""
    if request.user.role != 'student':
        return JsonResponse({
            'status': 'error',
            'message': 'Access denied'
        }, status=403)
    
    # Get or create student balance
    balance, created = StudentBalance.objects.get_or_create(student=request.user)
    
    # Get all invoices for this student
    invoices = Invoice.objects.filter(student=request.user).order_by('-issue_date')
    
    invoices_data = []
    for invoice in invoices:
        invoices_data.append({
            'id': invoice.id,
            'invoice_number': invoice.invoice_number,
            'issue_date': invoice.issue_date.strftime('%Y-%m-%d'),
            'due_date': invoice.due_date.strftime('%Y-%m-%d') if invoice.due_date else '',
            'total_amount': float(invoice.total_amount),
            'amount_paid': float(invoice.amount_paid),
            'status': invoice.status,
            'description': invoice.description,
        })
    
    return JsonResponse({
        'status': 'success',
        'balance': {
            'amount_due': float(balance.amount_due),
            'total_paid': float(balance.total_paid),
            'status': balance.get_status(),
            'last_invoice_date': balance.last_invoice_date.strftime('%Y-%m-%d') if balance.last_invoice_date else '',
            'last_payment_date': balance.last_payment_date.strftime('%Y-%m-%d') if balance.last_payment_date else '',
        },
        'invoices': invoices_data
    })

@login_required
def clear_notifications(request):
    notifications = Notification.objects.filter(recipients=request.user)
    for note in notifications:
        note.recipients.remove(request.user)
        if note.recipients.count() == 0:
            note.delete()
    messages.success(request, 'Notifications cleared successfully.')

    referer = request.META.get('HTTP_REFERER', '')
    if 'accounts' in referer:
        return redirect('accounts_dashboard')

    # Site-level admins should go to the superadmin dashboard;
    # school admins remain on the regular admins dashboard.
    if request.user.role == 'site_admin':
        return redirect('superadmin_dashboard')
    if request.user.role == 'school_admin':
        return redirect('dashboard')
    if request.user.role == 'accounts_clerk':
        return redirect('accounts_dashboard')
    if request.user.role == 'teacher':
        return redirect('teacher_dashboard')
    if request.user.role == 'student':
        return redirect('student_dashboard')

    return redirect('dashboard')

@login_required
def notifications_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Authentication required.'}, status=401)

    school_settings = SchoolSettings.get_current()
    expiry_days = max(school_settings.notification_expiry_days or 30, 0)
    notes = Notification.objects.filter(recipients=request.user).order_by('-created_at')
    if expiry_days > 0:
        notes = notes.filter(created_at__gte=timezone.now() - timedelta(days=expiry_days))
    notes = notes[:10]

    notifications_data = [
        {
            'id': note.id,
            'type': 'notification',
            'message': note.message,
            'created_by': note.created_by.get_full_name() if note.created_by else 'System',
            'created_at': note.created_at.strftime('%Y-%m-%d %H:%M'),
            'is_read': note.is_read,
        }
        for note in notes
    ]
    return JsonResponse({'status': 'success', 'notifications': notifications_data})
    notifications_data = [
        {
            'id': note.id,
            'message': note.message,
            'created_by': note.created_by.get_full_name() if note.created_by else 'System',
            'created_at': note.created_at.strftime('%Y-%m-%d %H:%M'),
            'is_read': note.is_read,
            'type': 'notification',
        }
        for note in notes
    ]

    return JsonResponse({'status': 'success', 'notifications': notifications_data})

@login_required
def student_payment_history(request):
    """API endpoint to get student payment history"""
    if request.user.role != 'student':
        return JsonResponse({
            'status': 'error',
            'message': 'Access denied'
        }, status=403)
    
    # Get all payments for this student
    payments = Payment.objects.filter(student=request.user).order_by('-payment_date')
    
    payments_data = []
    for payment in payments:
        payments_data.append({
            'id': payment.id,
            'receipt_number': payment.receipt_number,
            'payment_date': payment.payment_date.strftime('%Y-%m-%d'),
            'amount': float(payment.amount),
            'payment_method': payment.payment_method,
            'payer_name': payment.payer_name,
            'reference_number': payment.reference_number,
            'notes': payment.notes,
        })
    
    return JsonResponse({
        'status': 'success',
        'payments': payments_data,
        'total_collected': float(Payment.objects.filter(student=request.user).aggregate(Sum('amount'))['amount__sum'] or 0)
    })

# Accounts Clerk Views
@login_required
def accounts_dashboard(request):
    """Main dashboard for accounts clerk"""
    if request.user.role not in ['accounts_clerk', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    # Get finance controls
    school_settings = SchoolSettings.get_current()
    try:
        dashboard_features = json.loads(school_settings.clerk_dashboard_features)
    except:
        dashboard_features = {'financial_summary': True, 'payment_history': True, 'invoice_list': True, 'student_balances': True, 'expense_tracking': True, 'reports': True}
    
    context = {
        'section': 'dashboard'
    }
    
    # Financial Summary
    if dashboard_features.get('financial_summary', True):
        total_outstanding = scope_queryset_to_school(request, StudentBalance.objects, 'student__school').aggregate(Sum('amount_due'))['amount_due__sum'] or 0
        total_paid = scope_queryset_to_school(request, Payment.objects, 'student__school').aggregate(Sum('amount'))['amount__sum'] or 0
        total_expenses = scope_queryset_to_school(request, Expense.objects, 'recorded_by__school').aggregate(Sum('amount'))['amount__sum'] or 0
        context['total_outstanding'] = total_outstanding
        context['total_paid'] = total_paid
        context['total_expenses'] = total_expenses
    
    # Overdue Count
    if dashboard_features.get('payment_history', True) or dashboard_features.get('financial_summary', True):
        context['overdue_count'] = scope_queryset_to_school(request, StudentBalance.objects.filter(amount_due__gt=0), 'student__school').count()
    
    # Recent Payments
    if dashboard_features.get('payment_history', True):
        context['recent_payments'] = scope_queryset_to_school(request, Payment.objects.select_related('student'), 'student__school')[0:10]

    # Notifications
    context['user_notifications'] = Notification.objects.filter(recipients=request.user).order_by('-created_at')[:5]
    
    # Recent Invoices
    if dashboard_features.get('invoice_list', True):
        context['recent_invoices'] = scope_queryset_to_school(request, Invoice.objects.select_related('student').order_by('-issue_date'), 'student__school')[:10]

    # Recent POS activity
    context['recent_purchases'] = scope_queryset_to_school(request, Purchase.objects.select_related('product', 'supplier').order_by('-purchase_date'), 'school')[:5]
    context['recent_sales'] = scope_queryset_to_school(request, Sale.objects.select_related('product', 'student').order_by('-sale_date'), 'school')[:5]
    context['low_stock_products'] = scope_queryset_to_school(request, Product.objects.filter(current_stock__lte=F('reorder_level'), is_active=True).order_by('current_stock'), 'school')[:5]

    # Dashboard Features visibility
    context['dashboard_features'] = dashboard_features
    context['clerk_permissions'] = {
        'can_send_invoices': school_settings.clerk_can_send_invoices,
        'can_record_payments': school_settings.clerk_can_record_payments,
        'can_record_expenses': school_settings.clerk_can_record_expenses,
        'can_delete_records': school_settings.clerk_can_delete_records,
    }
    
    return render(request, 'school/accounts/dashboard.html', context)

@login_required
def accounts_payments_overview(request):
    if request.user.role not in ['accounts_clerk', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    return render(request, 'school/accounts/payments_overview.html', {
        'section': 'payments',
    })

@login_required
def pos_dashboard(request):
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')
    # Count suppliers belonging to this school and legacy (no-school) suppliers separately
    suppliers_count_school = Supplier.objects.filter(school=current_school).count()
    suppliers_count_legacy = Supplier.objects.filter(school__isnull=True).count()
    suppliers_count = suppliers_count_school
    products_count = Product.objects.filter(school=current_school).count()
    purchases_count = Purchase.objects.filter(school=current_school).count()
    sales_count = Sale.objects.filter(school=current_school).count()

    # Financial aggregates for POS overview
    sales_agg = Sale.objects.filter(school=current_school).aggregate(total=Sum('total_amount'))
    purchases_agg = Purchase.objects.filter(school=current_school).aggregate(total=Sum('total_cost'))
    total_sales = sales_agg.get('total') or Decimal('0.00')
    total_purchases = purchases_agg.get('total') or Decimal('0.00')
    sales_margin_expr = ExpressionWrapper(
        (F('unit_price') - F('product__purchase_price')) * F('quantity'),
        output_field=DecimalField(max_digits=14, decimal_places=2)
    )
    net_income = Sale.objects.filter(school=current_school).aggregate(total=Sum(sales_margin_expr)).get('total') or Decimal('0.00')

    return render(request, 'school/accounts/pos_dashboard.html', {
        'section': 'pos',
        'suppliers_count': suppliers_count,
        'suppliers_count_legacy': suppliers_count_legacy,
        'products_count': products_count,
        'purchases_count': purchases_count,
        'sales_count': sales_count,
        'total_sales': total_sales,
        'total_purchases': total_purchases,
        'net_income': net_income,
    })

@login_required
def suppliers(request):
    if request.user.role not in ['accounts_clerk', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        contact_person = request.POST.get('contact_person', '').strip()
        phone = request.POST.get('phone', '').strip()
        email = request.POST.get('email', '').strip()
        product_name = request.POST.get('product_name', '').strip()
        product_category = request.POST.get('product_category', '').strip()
        notes = request.POST.get('notes', '').strip()

        if not name:
            messages.error(request, 'Supplier name is required.')
        elif not product_name:
            messages.error(request, 'Product name is required.')
        else:
            supplier = Supplier.objects.create(
                school=current_school,
                name=name,
                contact_person=contact_person,
                phone=phone,
                email=email,
                notes=notes,
            )
            Product.objects.create(
                school=current_school,
                supplier=supplier,
                name=product_name,
                category=product_category,
            )
            messages.success(request, f'Supplier "{name}" created successfully.')
            return redirect('suppliers')
    suppliers = Supplier.objects.filter(Q(school=current_school) | Q(school__isnull=True)).order_by('name').prefetch_related('products')
    for supplier in suppliers:
        categories = sorted({product.category.strip() for product in supplier.products.all() if product.category and product.category.strip()})
        product_names = [product.name for product in supplier.products.all() if product.name]
        supplier.product_categories = ', '.join(categories) if categories else '—'
        supplier.product_names = ', '.join(product_names) if product_names else '—'

    context = {'suppliers': suppliers, 'section': 'suppliers'}
    return render(request, 'school/accounts/suppliers.html', context)

@login_required
def delete_supplier(request, supplier_id):
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    supplier = Supplier.objects.filter(id=supplier_id).filter(Q(school=current_school) | Q(school__isnull=True)).first()
    if not supplier:
        messages.error(request, 'Supplier not found.')
        return redirect('suppliers')

    if request.method == 'POST':
        supplier.delete()
        messages.success(request, f'Supplier "{supplier.name}" deleted successfully.')
    return redirect('suppliers')

@login_required
def products(request):
    if request.user.role not in ['accounts_clerk', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        sku = request.POST.get('sku', '').strip() or None
        category = request.POST.get('category', '').strip()
        supplier_id = request.POST.get('supplier')
        purchase_price = Decimal(request.POST.get('purchase_price', 0))
        selling_price = Decimal(request.POST.get('selling_price', 0))
        reorder_level = int(request.POST.get('reorder_level', 0) or 0)
        unit = request.POST.get('unit', 'pcs').strip()
        description = request.POST.get('description', '').strip()

        supplier = None
        if supplier_id:
            supplier = Supplier.objects.filter(id=supplier_id).filter(Q(school=current_school) | Q(school__isnull=True)).first()
        current_stock = int(request.POST.get('quantity', 0) or 0)

        if not name:
            messages.error(request, 'Product name is required.')
        elif not current_school:
            messages.error(request, 'Unable to determine school context.')
        else:
            same_name = Product.objects.filter(school=current_school, name__iexact=name).first()
            if same_name and (same_name.purchase_price != purchase_price or same_name.selling_price != selling_price):
                messages.error(request, 'A product with this name already exists. Use a different product name or update the existing item instead.')
            else:
                existing_product = Product.objects.filter(
                    school=current_school,
                    name__iexact=name,
                    purchase_price=purchase_price,
                    selling_price=selling_price,
                ).first()
                if existing_product:
                    existing_product.current_stock = F('current_stock') + current_stock
                    existing_product.save(update_fields=['current_stock'])
                    existing_product.refresh_from_db(fields=['current_stock'])
                    messages.success(request, f'Stock for "{existing_product.name}" increased by {current_stock}. New remaining quantity is {existing_product.current_stock}.')
                else:
                    Product.objects.create(
                        school=current_school,
                        name=name,
                        sku=sku,
                        category=category,
                        supplier=supplier,
                        purchase_price=purchase_price,
                        selling_price=selling_price,
                        current_stock=current_stock,
                        reorder_level=reorder_level,
                        unit=unit,
                        description=description,
                    )
                    messages.success(request, f'Product "{name}" added successfully.')
            return redirect('products')

    products = Product.objects.order_by('name')
    if current_school:
        products = products.filter(school=current_school)
    else:
        products = products.none()
    total_remaining = products.aggregate(total=Sum('current_stock'))['total'] or 0
    if current_school:
        suppliers = Supplier.objects.filter(Q(school=current_school) | Q(school__isnull=True)).order_by('name')
    else:
        suppliers = Supplier.objects.none()
    context = {
        'products': products,
        'suppliers': suppliers,
        'section': 'products',
        'total_remaining': total_remaining,
    }
    return render(request, 'school/accounts/products.html', context)

@login_required
def delete_product(request, product_id):
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    product = Product.objects.filter(id=product_id, school=current_school).first()
    if not product:
        messages.error(request, 'Product not found.')
        return redirect('products')

    if request.method == 'POST':
        product.delete()
        messages.success(request, f'Product "{product.name}" deleted successfully.')
    return redirect('products')

@login_required
def purchases(request):
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    products = Product.objects.select_related('supplier').order_by('name')
    if current_school:
        products = products.filter(school=current_school)
    else:
        products = products.none()

    # DEBUG: log request info to a file for troubleshooting blank purchases page
    try:
        with open('purchases_debug.txt', 'a', encoding='utf-8') as _f:
            _f.write(f"{timezone.now().isoformat()} | user={getattr(request.user, 'username', None)} authenticated={request.user.is_authenticated} role={getattr(request.user, 'role', None)} current_school={getattr(current_school, 'id', None)} products={products.count()}\n")
    except Exception:
        pass

    if request.method == 'POST':
        supplier_id = request.POST.get('supplier')
        product_id = request.POST.get('product')
        quantity = int(request.POST.get('quantity', 0) or 0)
        unit_cost = Decimal(request.POST.get('unit_cost', 0))
        reference_number = request.POST.get('reference_number', '').strip()
        notes = request.POST.get('notes', '').strip()

        supplier = Supplier.objects.filter(id=supplier_id).filter(Q(school=current_school) | Q(school__isnull=True)).first() if supplier_id else None
        product = Product.objects.filter(id=product_id).first()

        if not product or (current_school and product.school_id != current_school.id):
            messages.error(request, 'Please select a valid product.')
        elif quantity <= 0:
            messages.error(request, 'Quantity must be greater than zero.')
        else:
            Purchase.objects.create(
                school=current_school or product.school,
                supplier=supplier,
                product=product,
                quantity=quantity,
                unit_cost=unit_cost,
                reference_number=reference_number,
                notes=notes,
                recorded_by=request.user,
            )
            messages.success(request, f'Purchase of {quantity} {product.unit} of "{product.name}" recorded.')
            return redirect('purchases')

    purchases = Purchase.objects.select_related('product', 'supplier').order_by('-purchase_date')
    if current_school:
        purchases = purchases.filter(school=current_school)
    if current_school:
        suppliers = Supplier.objects.filter(Q(school=current_school) | Q(school__isnull=True)).order_by('name')
    else:
        suppliers = Supplier.objects.none()
    context = {'purchases': purchases, 'products': products, 'suppliers': suppliers, 'section': 'purchases'}
    return render(request, 'school/accounts/purchases.html', context)

@login_required
def sales(request):
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    current_school = get_current_school(request)
    products = Product.objects.order_by('name')
    if current_school:
        products = products.filter(school=current_school)
    else:
        products = products.none()
    students = User.objects.filter(role='student')
    if current_school:
        students = students.filter(school=current_school)
    else:
        students = students.none()
    students = students.order_by('first_name', 'last_name')

    if request.method == 'POST':
        product_id = request.POST.get('product')
        student_id = request.POST.get('student')
        buyer_name = request.POST.get('buyer_name', '').strip()
        quantity = int(request.POST.get('quantity', 0) or 0)
        unit_price = Decimal(request.POST.get('unit_price', 0))
        reference_number = request.POST.get('reference_number', '').strip()
        notes = request.POST.get('notes', '').strip()

        product = Product.objects.filter(id=product_id).first()
        student = None
        if student_id:
            student = User.objects.filter(id=student_id, role='student').first()
            if student and current_school and student.school_id != current_school.id:
                student = None

        if not product or (current_school and product.school_id != current_school.id):
            messages.error(request, 'Please select a valid product.')
        elif quantity <= 0:
            messages.error(request, 'Quantity must be greater than zero.')
        elif quantity > product.current_stock:
            messages.error(request, 'Insufficient stock available for this sale.')
        elif not student and not buyer_name:
            messages.error(request, 'Buyer name is required if no student is selected.')
        else:
            Sale.objects.create(
                school=current_school or product.school,
                product=product,
                student=student,
                buyer_name=buyer_name,
                quantity=quantity,
                unit_price=unit_price or product.selling_price,
                reference_number=reference_number,
                notes=notes,
                sold_by=request.user,
            )
            messages.success(request, f'Sale of {quantity} {product.unit} of "{product.name}" recorded.')
            return redirect('sales')

    sales = Sale.objects.select_related('product', 'student').order_by('-sale_date')
    if current_school:
        sales = sales.filter(school=current_school)
    # If navigated from POS dashboard, allow showing the record form immediately via ?show_form=1
    show_sale_form = bool(request.GET.get('show_form') or request.GET.get('show_sale'))

    context = {
        'sales': sales,
        'products': products,
        'students': students,
        'section': 'sales',
        'show_sale_form': show_sale_form,
    }
    return render(request, 'school/accounts/sales.html', context)

@login_required
def accounts_summary(request):
    if request.user.role != 'accounts_clerk':
        return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)
    # Sum of unpaid invoices (what the school is owed)
    total_outstanding = scope_queryset_to_school(request, StudentBalance.objects, 'student__school').aggregate(Sum('amount_due'))['amount_due__sum'] or Decimal('0.00')

    # Total payments received from invoices
    total_paid = scope_queryset_to_school(request, Payment.objects, 'student__school').aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')

    # Expenses recorded against the school
    total_expenses = scope_queryset_to_school(request, Expense.objects, 'recorded_by__school').aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')

    # POS / Sales and Purchases to compute net income from sales
    sales_agg = scope_queryset_to_school(request, Sale.objects, 'school').aggregate(total=Sum('total_amount'))
    purchases_agg = scope_queryset_to_school(request, Purchase.objects, 'school').aggregate(total=Sum('total_cost'))
    total_sales = sales_agg.get('total') or Decimal('0.00')
    total_purchases = purchases_agg.get('total') or Decimal('0.00')
    sales_margin_expr = ExpressionWrapper(
        (F('unit_price') - F('product__purchase_price')) * F('quantity'),
        output_field=DecimalField(max_digits=14, decimal_places=2)
    )
    net_income = scope_queryset_to_school(request, Sale.objects.annotate(margin=sales_margin_expr), 'school').aggregate(total=Sum('margin')).get('total') or Decimal('0.00')

    # Available funds = payments received (invoices) + net income from sales - expenses
    available_funds = (total_paid + net_income) - total_expenses

    overdue_count = scope_queryset_to_school(request, StudentBalance.objects.filter(amount_due__gt=0), 'student__school').count()

    return JsonResponse({
        'status': 'success',
        'summary': {
            'total_owed': float(total_outstanding),
            'total_paid': float(total_paid),
            'total_expenses': float(total_expenses),
            'net_income': float(net_income),
            'available_funds': float(available_funds),
            'overdue_count': overdue_count,
        }
    })

@login_required
def student_balances(request):
    """View all student balances"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    search_query = request.GET.get('q', '')
    sort_by = request.GET.get('sort', '-amount_due')
    
    balances = scope_queryset_to_school(request, StudentBalance.objects.select_related('student'), 'student__school')
    
    if search_query:
        balances = balances.filter(
            Q(student__first_name__icontains=search_query) |
            Q(student__last_name__icontains=search_query) |
            Q(student__username__icontains=search_query) |
            Q(student__admission_number__icontains=search_query)
        )
    
    balances = balances.order_by(sort_by)
    
    context = {
        'balances': balances,
        'search_query': search_query,
        # Total owed (sum of unpaid invoice amounts)
        'total_owed': scope_queryset_to_school(request, StudentBalance.objects, 'student__school').aggregate(Sum('amount_due'))['amount_due__sum'] or Decimal('0.00'),
        # Available funds = payments received + net income from sales - expenses (initial server-side value)
        'available_funds': (
            (scope_queryset_to_school(request, Payment.objects, 'student__school').aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00'))
            + ((scope_queryset_to_school(request, Sale.objects, 'school').aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')) - (scope_queryset_to_school(request, Purchase.objects, 'school').aggregate(total=Sum('total_cost'))['total'] or Decimal('0.00')))
            - (scope_queryset_to_school(request, Expense.objects, 'recorded_by__school').aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00'))
        ),
    }
    context['section'] = 'balances'
    return render(request, 'school/accounts/student_balances.html', context)

@login_required
def student_detail(request, student_id):
    """View individual student balance and payment history (accounts clerk/admin)"""
    user_to_view = get_object_or_404(User, id=student_id)
    current_school = get_current_school(request)
    
    if request.user.role == 'accounts_clerk':
        # Accounts clerk can only view students in their own school
        if user_to_view.role != 'student' or not current_school or user_to_view.school_id != current_school.id:
            messages.error(request, 'Access denied')
            return redirect('dashboard')
    elif request.user.role == 'school_admin':
        if not current_school or user_to_view.school_id != current_school.id:
            messages.error(request, 'Access denied')
            return redirect('dashboard')
    elif request.user.role not in ['site_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    # Get student balance and financial data only for students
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
        'user_role': user_to_view.role,  # Pass the role being viewed
        'current_user_role': request.user.role,  # Pass current logged-in user's role
        'available_credit': balance.available_credit if balance else 0,
        'total_invoices': total_invoices,
        'total_paid': total_paid,
        'computed_due': computed_due,
    }
    return render(request, 'school/accounts/student_detail.html', context)


@login_required
def view_user(request, user_id):
    """View account details for any user from User Management."""
    user_to_view = get_object_or_404(User, id=user_id)
    current_school = get_current_school(request)

    if request.user.role == 'school_admin':
        if not current_school or user_to_view.school_id != current_school.id:
            messages.error(request, 'Access denied.')
            return redirect('dashboard')

    if request.user.role == 'accounts_clerk':
        if user_to_view.role != 'student' or not current_school or user_to_view.school_id != current_school.id:
            messages.error(request, 'Access denied.')
            return redirect('dashboard')

    if request.user.role not in ['site_admin', 'school_admin', 'accounts_clerk']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    # If this is an AJAX/JSON request, return JSON data for the user
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('format') == 'json'
    if request.method == 'GET' and is_ajax:
        data = {
            'id': user_to_view.id,
            'first_name': user_to_view.first_name,
            'last_name': user_to_view.last_name,
            'email': user_to_view.email,
            'username': user_to_view.username,
            'role': user_to_view.role,
            'phone': user_to_view.phone,
            'class_name': user_to_view.class_name,
            'admission_number': user_to_view.admission_number,
            'teacher_subjects': user_to_view.teacher_subjects,
            'is_class_teacher': user_to_view.is_class_teacher,
            'class_teacher_of': user_to_view.class_teacher_of,
            'class_teacher_stream': user_to_view.class_teacher_stream,
            'transport_mode': user_to_view.transport_mode,
            'transport_route': user_to_view.transport_route,
            'transport_pickup_point': user_to_view.transport_pickup_point,
            'transport_contact_name': user_to_view.transport_contact_name,
            'transport_contact_phone': user_to_view.transport_contact_phone,
            'parent_address': user_to_view.parent_address,
            'is_active': user_to_view.is_active,
            'date_joined': user_to_view.date_joined.isoformat() if user_to_view.date_joined else None,
        }
        return JsonResponse({'status': 'ok', 'user': data, 'role_choices': User.ROLE_CHOICES})

    # Allow admins to edit any user, or users to edit their own account
    if request.method == 'POST':
        is_own_account = request.user.id == user_to_view.id
        is_admin = request.user.role in ['site_admin', 'school_admin']
        
        if not is_own_account and not is_admin:
            if is_ajax:
                return JsonResponse({'status': 'error', 'message': 'Access denied. You can only edit your own account.'}, status=403)
            messages.error(request, 'Access denied. You can only edit your own account.')
            return redirect('dashboard')

        # update editable fields
        user_to_view.first_name = request.POST.get('first_name', user_to_view.first_name).strip()
        user_to_view.last_name = request.POST.get('last_name', user_to_view.last_name).strip()
        user_to_view.email = request.POST.get('email', user_to_view.email).strip() or None
        user_to_view.username = request.POST.get('username', user_to_view.username).strip()
        
        # role and is_active can only be changed by admins
        if is_admin:
            new_role = request.POST.get('role')
            if new_role in [r[0] for r in User.ROLE_CHOICES]:
                user_to_view.role = new_role
            user_to_view.is_active = request.POST.get('is_active') == 'on'
        
        # optional common fields
        user_to_view.phone = request.POST.get('phone', user_to_view.phone) or None

        # optional student-specific fields
        user_to_view.class_name = request.POST.get('class_name', user_to_view.class_name) or None
        user_to_view.admission_number = request.POST.get('admission_number', user_to_view.admission_number) or None
        user_to_view.birth_certificate_number = request.POST.get('birth_certificate_number', user_to_view.birth_certificate_number) or None
        
        # handle date of birth (comes in YYYY-MM-DD format from HTML5 date input)
        dob_str = request.POST.get('date_of_birth', '').strip()
        if dob_str:
            try:
                # Parse YYYY-MM-DD format from HTML5 date input
                user_to_view.date_of_birth = datetime.strptime(dob_str, '%Y-%m-%d').date()
            except (ValueError, TypeError):
                # If parsing fails, just set to None
                user_to_view.date_of_birth = None
        else:
            user_to_view.date_of_birth = None
        
        user_to_view.parent_name = request.POST.get('parent_name', user_to_view.parent_name) or ''
        user_to_view.parent_phone = request.POST.get('parent_phone', user_to_view.parent_phone) or ''
        user_to_view.parent_email = request.POST.get('parent_email', user_to_view.parent_email) or ''
        user_to_view.parent_address = request.POST.get('parent_address', user_to_view.parent_address) or ''
        user_to_view.transport_mode = request.POST.get('transport_mode', user_to_view.transport_mode) or ''
        user_to_view.transport_route = request.POST.get('transport_route', user_to_view.transport_route) or ''
        user_to_view.transport_pickup_point = request.POST.get('transport_pickup_point', user_to_view.transport_pickup_point) or ''
        user_to_view.transport_contact_name = request.POST.get('transport_contact_name', user_to_view.transport_contact_name) or ''
        user_to_view.transport_contact_phone = request.POST.get('transport_contact_phone', user_to_view.transport_contact_phone) or ''

        # optional teacher-specific fields
        user_to_view.teacher_subjects = request.POST.get('teacher_subjects', user_to_view.teacher_subjects) or ''
        user_to_view.is_class_teacher = request.POST.get('is_class_teacher') == 'on'
        user_to_view.class_teacher_of = request.POST.get('class_teacher_of', user_to_view.class_teacher_of) or ''
        user_to_view.class_teacher_stream = request.POST.get('class_teacher_stream', user_to_view.class_teacher_stream) or ''

        # password change (optional)
        new_password = request.POST.get('password', '').strip()
        try:
            if new_password:
                user_to_view.set_password(new_password)
            # validate and save
            user_to_view.full_clean()
            user_to_view.save()
            if is_ajax:
                return JsonResponse({'status': 'ok', 'message': 'User updated successfully.'})
            messages.success(request, 'User updated successfully.')
            return redirect('view_user', user_id=user_to_view.id)
        except ValidationError as e:
            if is_ajax:
                error_dict = e.message_dict if hasattr(e, 'message_dict') else {'error': str(e)}
                return JsonResponse({'status': 'error', 'errors': error_dict}, status=400)
            messages.error(request, f'Validation error: {e}')
        except Exception as e:
            if is_ajax:
                return JsonResponse({'status': 'error', 'errors': {'error': str(e)}}, status=400)
            messages.error(request, f'Error: {str(e)}')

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
        'user_role': user_to_view.role,  # Pass the role being viewed
        'current_user_role': request.user.role,  # Pass current logged-in user's role
        'total_invoices': total_invoices,
        'total_paid': total_paid,
        'computed_due': computed_due,
        'role_choices': User.ROLE_CHOICES,
    }
    return render(request, 'school/user_detail.html', context)


@login_required
def create_invoice(request):
    """Create a new invoice"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    current_school = get_current_school(request)
    if request.user.role == 'accounts_clerk' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    if request.method == 'POST':
        student_ids = request.POST.getlist('student_ids')
        amount = Decimal(request.POST.get('amount', 0))
        description = request.POST.get('description', '')
        due_days = int(request.POST.get('due_days', 30))
        
        created_count = 0
        for student_id in student_ids:
            try:
                student = User.objects.get(id=student_id, role='student', school=current_school)
                # Generate invoice number
                last_invoice = Invoice.objects.all().order_by('-id').first()
                invoice_num = f"INV-{datetime.now().year}-{(last_invoice.id if last_invoice else 0) + 1:05d}"
                
                # Create invoice
                invoice = Invoice.objects.create(
                    invoice_number=invoice_num,
                    student=student,
                    total_amount=amount,
                    description=description,
                    due_date=timezone.now().date() + timedelta(days=due_days),
                    created_by=request.user,
                    status='sent'
                )
                
                # Add invoice item
                InvoiceItem.objects.create(
                    invoice=invoice,
                    description=description or 'School Fee',
                    quantity=1,
                    unit_price=amount,
                    amount=amount
                )
                
                # Update student balance and apply available credit or negative balance to the new invoice
                balance, _ = StudentBalance.objects.get_or_create(student=student)
                negative_balance_credit = max(Decimal('0'), -balance.amount_due)
                available_credit = balance.available_credit or Decimal('0')
                total_credit = negative_balance_credit + available_credit

                if total_credit > 0:
                    applied = min(total_credit, invoice.total_amount)
                    invoice.amount_paid = applied
                    invoice.status = 'paid' if applied >= invoice.total_amount else 'partial'
                    invoice.save()

                    remaining_to_apply = applied
                    if negative_balance_credit > 0:
                        consume = min(remaining_to_apply, negative_balance_credit)
                        balance.amount_due += consume
                        remaining_to_apply -= consume

                    if remaining_to_apply > 0:
                        balance.available_credit = max(Decimal('0'), available_credit - remaining_to_apply)

                    if invoice.amount_paid < invoice.total_amount:
                        balance.amount_due += invoice.total_amount - invoice.amount_paid
                else:
                    balance.amount_due += invoice.total_amount

                balance.last_invoice_date = timezone.now()
                balance.save()
                
                created_count += 1
            except User.DoesNotExist:
                continue
        
        messages.success(request, f'{created_count} invoice(s) created successfully')
        # Create targeted notification for acting user and admins
        try:
            note = Notification.objects.create(message=f'{created_count} invoice(s) created', created_by=request.user)
            note.recipients.add(request.user)
            admins = User.objects.filter(role__in=['site_admin', 'school_admin'])
            for a in admins:
                note.recipients.add(a)
        except Exception:
            pass
        return redirect('student_balances')
    
    # Get all students for the current school when appropriate
    students = User.objects.filter(role='student')
    if request.user.role != 'site_admin':
        students = students.filter(school=get_current_school(request))
    students = students.order_by('first_name')
    
    context = {'students': students, 'section': 'payments'}
    return render(request, 'school/accounts/create_invoice.html', context)

@login_required
def invoice_list(request):
    """List all invoices"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    invoices = scope_queryset_to_school(request, Invoice.objects.select_related('student').order_by('-issue_date'), 'student__school')
    status_filter = request.GET.get('status')
    
    if status_filter:
        invoices = invoices.filter(status=status_filter)
    
    context = {
        'invoices': invoices,
        'status_filter': status_filter,
        'section': 'payments',
    }
    return render(request, 'school/accounts/invoice_list.html', context)

@login_required
def record_payment(request):
    """Record a payment"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    current_school = get_current_school(request)
    # Check if clerk can record payments
    school_settings = SchoolSettings.get_current()
    if not school_settings.clerk_can_record_payments:
        messages.error(request, 'Recording payments is currently disabled by the school administrator.')
        return redirect('accounts_dashboard')
    
    if request.user.role != 'site_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('accounts_dashboard')
    
    if request.method == 'POST':
        student_id = request.POST.get('student')
        amount = Decimal(request.POST.get('amount', 0))
        payment_method = request.POST.get('payment_method')
        payer_name = request.POST.get('payer_name') or ''
        reference = request.POST.get('reference_number', '')
        category_id = request.POST.get('category')
        notes = request.POST.get('notes', '')
        invoice_id = request.POST.get('invoice')
        
        # Validate payment method is enabled
        try:
            payment_methods = json.loads(school_settings.payment_methods)
        except:
            payment_methods = {'mpesa': True, 'bank_transfer': True, 'cash': True, 'cheque': True}
        
        method_map = {'mpesa': 'M-Pesa', 'bank_transfer': 'Bank Transfer', 'cash': 'Cash', 'cheque': 'Cheque'}
        method_key = {v.lower(): k for k, v in method_map.items()}.get((payment_method or '').lower())
        
        if method_key and not payment_methods.get(method_key, False):
            messages.error(request, f'Payment method "{payment_method}" is not enabled. Please contact the administrator.')
            return redirect('record_payment')
        
        try:
            student = User.objects.get(id=student_id, role='student', school=current_school)

            if payment_method == 'mpesa':
                messages.error(request, 'Use the BrightPay STK popup flow to record Mpesa payments. Direct Mpesa submissions are not allowed.')
                return redirect('record_payment')

            # Generate receipt number
            last_receipt = Payment.objects.all().order_by('-id').first()
            receipt_num = f"RCP-{datetime.now().year}-{(last_receipt.id if last_receipt else 0) + 1:05d}"
            
            # Create payment
            payment = Payment.objects.create(
                student=student,
                amount=amount,
                payment_method=payment_method,
                payer_name=payer_name,
                reference_number=reference,
                receipt_number=receipt_num,
                notes=notes,
                recorded_by=request.user,
                category_id=category_id if category_id else None
            )
            
            # Link to invoice if provided
            if invoice_id:
                invoice = Invoice.objects.get(id=invoice_id, student__school=get_current_school(request))
                payment.save()

                balance, _ = StudentBalance.objects.get_or_create(student=student)
                invoice_remaining = max(Decimal('0'), invoice.total_amount - invoice.amount_paid)
                remaining_payment = amount

                if remaining_payment > invoice_remaining:
                    # Determine all unpaid amounts for the student
                    unpaid_invoices = list(Invoice.objects.filter(
                        student=student,
                        amount_paid__lt=F('total_amount')
                    ).order_by('-issue_date'))
                    total_unpaid_remaining = sum((inv.total_amount - inv.amount_paid) for inv in unpaid_invoices)

                    if remaining_payment > total_unpaid_remaining:
                        # If the payment exceeds all outstanding invoices, pay all others fully
                        # and let the selected invoice be overpaid.
                        excess = remaining_payment - total_unpaid_remaining
                        for other_invoice in unpaid_invoices:
                            if other_invoice.id == invoice.id:
                                continue
                            other_invoice.amount_paid = other_invoice.total_amount
                            other_invoice.status = 'paid'
                            other_invoice.save()

                        invoice.amount_paid = invoice.total_amount + excess
                        invoice.status = 'overpay'
                        invoice.save()
                        balance.amount_due = Decimal('0')
                    else:
                        # Pay the selected invoice first, then allocate excess to other invoices
                        invoice.amount_paid = invoice.total_amount
                        invoice.status = 'paid'
                        invoice.save()
                        remaining_payment -= invoice_remaining

                        other_invoices = Invoice.objects.filter(
                            student=student,
                            amount_paid__lt=F('total_amount')
                        ).exclude(id=invoice.id).order_by('issue_date')

                        for other_invoice in other_invoices:
                            if remaining_payment <= 0:
                                break

                            other_remaining = other_invoice.total_amount - other_invoice.amount_paid
                            applied = min(remaining_payment, other_remaining)
                            other_invoice.amount_paid += applied
                            remaining_payment -= applied

                            if other_invoice.amount_paid >= other_invoice.total_amount:
                                other_invoice.amount_paid = other_invoice.total_amount
                                other_invoice.status = 'paid'
                            else:
                                other_invoice.status = 'partial'
                            other_invoice.save()

                        if remaining_payment > 0:
                            balance.available_credit += remaining_payment
                        balance.amount_due = max(Decimal('0'), balance.amount_due - amount)
                else:
                    invoice.amount_paid += remaining_payment
                    invoice.status = 'partial'
                    invoice.save()
                    balance.amount_due = max(Decimal('0'), balance.amount_due - amount)
            else:
                # If no invoice is attached, allocate the payment to unpaid invoices first
                balance, _ = StudentBalance.objects.get_or_create(student=student)
                remaining_payment = amount
                open_invoices = list(Invoice.objects.filter(student=student, amount_paid__lt=F('total_amount')).order_by('-issue_date'))
                total_unpaid_remaining = sum((inv.total_amount - inv.amount_paid) for inv in open_invoices)

                if remaining_payment > total_unpaid_remaining and open_invoices:
                    # When payment exceeds all unpaid invoices, let the most recent invoice be overpaid
                    latest_invoice = open_invoices[0]
                    for invoice in open_invoices[1:]:
                        invoice.amount_paid = invoice.total_amount
                        invoice.status = 'paid'
                        invoice.save()

                    excess = remaining_payment - total_unpaid_remaining
                    latest_invoice.amount_paid = latest_invoice.total_amount + excess
                    latest_invoice.status = 'overpay'
                    latest_invoice.save()
                    balance.amount_due = Decimal('0')
                else:
                    for invoice in open_invoices:
                        if remaining_payment <= 0:
                            break

                        invoice_remaining = invoice.total_amount - invoice.amount_paid
                        applied = min(remaining_payment, invoice_remaining)
                        invoice.amount_paid += applied
                        remaining_payment -= applied

                        if invoice.amount_paid == invoice.total_amount:
                            invoice.status = 'paid'
                        else:
                            invoice.status = 'partial'
                        invoice.save()

                    if remaining_payment > 0:
                        balance.available_credit += remaining_payment

                    balance.amount_due = max(Decimal('0'), balance.amount_due - amount)

            balance.total_paid += amount
            balance.last_payment_date = timezone.now()
            balance.save()
            
            messages.success(request, f'Payment of Ksh {amount} recorded successfully')
            # Notification for payment
            try:
                note = Notification.objects.create(message=f'Payment of Ksh {amount} recorded for {student.get_full_name()}', created_by=request.user)
                note.recipients.add(request.user)
                admins = User.objects.filter(role__in=['site_admin', 'school_admin'])
                for a in admins:
                    note.recipients.add(a)
            except Exception:
                pass
            return redirect('student_balances')
        except Exception as e:
            messages.error(request, f'Error recording payment: {str(e)}')
    
    students = User.objects.filter(role='student')
    if request.user.role != 'site_admin':
        students = students.filter(school=get_current_school(request))
    students = students.order_by('first_name')
    categories = PaymentCategory.objects.all()
    selected_student_id = request.GET.get('student')
    if selected_student_id and not students.filter(id=selected_student_id).exists():
        selected_student_id = None

    context = {
        'students': students,
        'categories': categories,
        'selected_student_id': selected_student_id,
        'section': 'payments',
    }
    return render(request, 'school/accounts/record_payment.html', context)


@login_required
@require_POST
def record_payment_mpesa(request):
    """Start an M-Pesa STK push from the clerk payment popup."""
    if request.user.role not in ['accounts_clerk', 'school_admin', 'site_admin']:
        return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)

    current_school = get_current_school(request)
    if request.user.role != 'site_admin' and not current_school:
        return JsonResponse({'status': 'error', 'message': 'Unable to determine your school context.'}, status=400)

    student_id = request.POST.get('student')
    amount = request.POST.get('amount', '0')
    phone_number = request.POST.get('phone_number', '').strip()
    payer_name = request.POST.get('payer_name', '').strip()
    notes = request.POST.get('notes', '').strip()
    category_id = request.POST.get('category')

    try:
        amount_decimal = Decimal(amount)
    except Exception:
        return JsonResponse({'status': 'error', 'message': 'Invalid amount.'}, status=400)

    if not student_id or amount_decimal <= 0 or not phone_number:
        return JsonResponse({'status': 'error', 'message': 'Student, amount and phone number are required.'}, status=400)

    try:
        student = User.objects.get(id=student_id, role='student', school=current_school)
    except User.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Student not found.'}, status=404)

    if settings.BRIGHTPAY_USE_STUB and not getattr(settings, 'ALLOW_BRIGHTPAY_STUB', False):
        return JsonResponse({'status': 'error', 'message': 'BrightPay stub mode is not allowed for real payment recording. Set BRIGHTPAY_USE_STUB=False and provide real gateway credentials.'}, status=400)

    try:
        from payments.brightpay_service import BrightPayService
        brightpay = BrightPayService()
        reference = f"CLERK-{datetime.now().strftime('%Y%m%d%H%M%S')}-{student.id}-{abs(hash(str(amount_decimal)))}"
        response = brightpay.initiate_payment(
            phone_number=phone_number,
            amount=str(amount_decimal),
            reference=reference,
        )
    except Exception as exc:
        return JsonResponse({'status': 'error', 'message': f'BrightPay initiation failed: {exc}'}, status=400)

    gateway_reference = reference
    if isinstance(response, dict):
        status_value = str(response.get('status', '')).lower()
        if status_value and status_value not in {'accepted', 'success', 'pending', 'completed'}:
            return JsonResponse({'status': 'error', 'message': f'BrightPay rejected the payment request: {response.get("message") or "Unknown gateway error"}.'}, status=400)
        gateway_reference = response.get('reference') or response.get('checkout_id') or response.get('payment_id') or response.get('transaction_id') or reference
    else:
        return JsonResponse({'status': 'error', 'message': 'BrightPay did not return a valid response.'}, status=400)

    last_receipt = Payment.objects.all().order_by('-id').first()
    receipt_num = f"RCP-{datetime.now().year}-{(last_receipt.id if last_receipt else 0) + 1:05d}"

    payment = Payment.objects.create(
        student=student,
        amount=amount_decimal,
        payment_method='mpesa',
        payer_name=payer_name or student.get_full_name() or student.username,
        reference_number=gateway_reference,
        phone_number=phone_number,
        receipt_number=receipt_num,
        notes=notes,
        recorded_by=request.user,
        category_id=category_id if category_id else None,
    )

    return JsonResponse({
        'status': 'success',
        'message': f'BrightPay STK push sent to {phone_number}. Enter your PIN to complete the payment.',
        'payment_id': payment.id,
        'reference_number': payment.reference_number,
    })

@login_required
def payment_history(request):
    """View payment history"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    payments = scope_queryset_to_school(request, Payment.objects.select_related('student', 'category').order_by('-payment_date'), 'student__school')
    
    # Filter by date range
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    
    if start_date:
        payments = payments.filter(payment_date__gte=start_date)
    if end_date:
        payments = payments.filter(payment_date__lte=end_date)
    
    total_collected = payments.aggregate(Sum('amount'))['amount__sum'] or 0
    
    school_settings = SchoolSettings.get_current()
    context = {
        'payments': payments,
        'total_collected': total_collected,
        'payment_receipts_enabled': school_settings.payment_receipts_enabled,
        'section': 'payments',
    }
    return render(request, 'school/accounts/payment_history.html', context)

@login_required
def payment_receipt(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id)
    current_school = get_current_school(request)
    school_settings = SchoolSettings.get_current()
    if not school_settings.payment_receipts_enabled:
        messages.error(request, 'Receipt printing is disabled by the administrator.')
        if request.user.role == 'accounts_clerk':
            return redirect('payment_history')
        return redirect('student_payments')

    if request.user.role == 'student' and payment.student != request.user:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    if request.user.role in ['school_admin', 'accounts_clerk']:
        if not current_school or payment.student.school_id != current_school.id:
            messages.error(request, 'Access denied')
            return redirect('dashboard')
    elif request.user.role not in ['site_admin', 'student']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    context = {
        'payment': payment,
        'school_settings': school_settings,
        'section': 'payments',
    }
    return render(request, 'school/payment_receipt.html', context)

@login_required
def payment_receipt_ajax(request, payment_id):
    """AJAX endpoint to fetch receipt HTML for in-page preview"""
    payment = get_object_or_404(Payment, id=payment_id)
    current_school = get_current_school(request)
    school_settings = SchoolSettings.get_current()

    if not school_settings.payment_receipts_enabled:
        return JsonResponse({'success': False, 'error': 'Receipt printing is disabled by the administrator.'})

    if request.user.role == 'student' and payment.student != request.user:
        return JsonResponse({'success': False, 'error': 'Access denied'})
    if request.user.role in ['school_admin', 'accounts_clerk']:
        if not current_school or payment.student.school_id != current_school.id:
            return JsonResponse({'success': False, 'error': 'Access denied'})
    elif request.user.role not in ['site_admin', 'student']:
        return JsonResponse({'success': False, 'error': 'Access denied'})

    # Use actual school name from School model if available, otherwise fall back to SchoolSettings
    actual_school_name = current_school.name if current_school else school_settings.school_name
    actual_school_address = current_school.address if current_school else school_settings.school_address
    actual_school_phone = current_school.phone if current_school else school_settings.school_phone
    actual_school_email = current_school.email if current_school else school_settings.school_email
    actual_school_logo = current_school.logo.url if current_school and current_school.logo else (school_settings.school_logo_url if school_settings.school_logo_url else None)

    context = {
        'payment': payment,
        'school_settings': school_settings,
        'school_name': actual_school_name,
        'school_address': actual_school_address,
        'school_phone': actual_school_phone,
        'school_email': actual_school_email,
        'school_logo_url': actual_school_logo,
        'section': 'payments',
    }

    # Render the receipt HTML using standalone template (no base.html)
    receipt_html = render_to_string('school/payment_receipt_standalone.html', context, request=request)

    return JsonResponse({'success': True, 'html': receipt_html})

@login_required
def subscription_receipt_ajax(request, subscription_id):
    """AJAX endpoint to fetch subscription receipt HTML for in-page preview"""
    if not is_super_admin(request.user):
        return JsonResponse({'success': False, 'error': 'Access denied. Superadmin privileges required.'})

    subscription = get_object_or_404(Subscription, id=subscription_id)
    school = subscription.school

    context = {
        'subscription': subscription,
        'school': school,
        'section': 'schools',
    }

    # Render the receipt HTML using standalone template
    receipt_html = render_to_string('school/subscription_receipt.html', context, request=request)

    return JsonResponse({'success': True, 'html': receipt_html})


@login_required
def school_admin_subscription(request):
    """School admin view to manage their subscription - view status, download receipt, get notifications"""
    if request.user.role != 'school_admin':
        messages.error(request, 'Access denied. School admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if not current_school:
        messages.error(request, 'No school associated with your account.')
        return redirect('dashboard')

    # Get all subscriptions for this school, ordered by most recent
    subscriptions = current_school.subscriptions.select_related('package', 'activated_by').order_by('-created_at')
    
    # Get active subscription
    active_subscription = current_school.get_active_subscription()
    
    # Calculate days until expiry
    days_until_expiry = None
    if active_subscription and not active_subscription.is_expired():
        days_until_expiry = (active_subscription.end_date - timezone.now()).days
    elif active_subscription and active_subscription.is_expired():
        days_until_expiry = 0

    # Check for subscription expiry warning (7 days before expiry)
    show_expiry_warning = False
    if days_until_expiry is not None and days_until_expiry <= 7 and days_until_expiry >= 0:
        show_expiry_warning = True

    context = {
        'school': current_school,
        'subscriptions': subscriptions,
        'active_subscription': active_subscription,
        'days_until_expiry': days_until_expiry,
        'show_expiry_warning': show_expiry_warning,
        'section': 'subscription',
    }

    return render(request, 'school/school_admin_subscription.html', context)


@login_required
def school_admin_subscription_receipt(request, subscription_id):
    """School admin view to download their subscription receipt"""
    if request.user.role != 'school_admin':
        messages.error(request, 'Access denied. School admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if not current_school:
        messages.error(request, 'No school associated with your account.')
        return redirect('dashboard')

    # Ensure the subscription belongs to the user's school
    subscription = get_object_or_404(Subscription, id=subscription_id, school=current_school)

    context = {
        'subscription': subscription,
        'school': current_school,
        'section': 'subscription',
    }

    return render(request, 'school/subscription_receipt.html', context)

@login_required
def school_admin_subscription_receipt_ajax(request, subscription_id):
    """AJAX endpoint for receipt preview in modal"""
    if request.user.role != 'school_admin':
        return HttpResponse('Access denied', status=403)

    current_school = get_current_school(request)
    if not current_school:
        return HttpResponse('No school associated with your account', status=400)

    subscription = get_object_or_404(Subscription, id=subscription_id, school=current_school)

    context = {
        'subscription': subscription,
        'school': current_school,
        'section': 'subscription',
    }

    return render(request, 'school/subscription_receipt.html', context)

@login_required
def school_admin_subscription_status_ajax(request):
    """AJAX endpoint for subscription status updates (for auto-refresh)"""
    if request.user.role != 'school_admin':
        return JsonResponse({'error': 'Access denied'}, status=403)

    current_school = get_current_school(request)
    if not current_school:
        return JsonResponse({'error': 'No school associated with your account'}, status=400)

    # Get active subscription
    active_subscription = current_school.get_active_subscription()
    
    # Calculate days until expiry
    days_until_expiry = None
    is_expired = False
    status = 'none'
    package_name = None
    start_date = None
    end_date = None
    
    if active_subscription:
        if active_subscription.is_expired():
            days_until_expiry = 0
            is_expired = True
            status = 'expired'
        else:
            days_until_expiry = (active_subscription.end_date - timezone.now()).days
            status = 'active'
        
        package_name = active_subscription.package.name
        start_date = active_subscription.start_date.isoformat()
        end_date = active_subscription.end_date.isoformat()
    
    return JsonResponse({
        'has_subscription': active_subscription is not None,
        'active_subscription': {
            'id': active_subscription.id if active_subscription else None,
            'package_name': package_name,
            'start_date': start_date,
            'end_date': end_date,
            'status': status,
            'days_until_expiry': days_until_expiry,
            'is_expired': is_expired,
        } if active_subscription else None,
        'timestamp': timezone.now().isoformat()
    })

@login_required
def record_expense(request):
    """Record an expense"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    # Redirect to unified expenses page (handles both listing and recording)
    return redirect('expense_list')

@login_required
def expense_list(request):
    """List all expenses"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    # Determine school settings and permission to record
    school_settings = SchoolSettings.get_current()
    can_record = True
    if request.user.role == 'accounts_clerk' and not school_settings.clerk_can_record_expenses:
        can_record = False

    # If the form was submitted on the unified page, handle creation here
    if request.method == 'POST':
        if not can_record:
            messages.error(request, 'Recording expenses is currently disabled by the school administrator.')
            return redirect('expense_list')

        expense_type = request.POST.get('expense_type')
        amount = Decimal(request.POST.get('amount', 0))
        payee_name = request.POST.get('payee_name')
        description = request.POST.get('description')
        reference = request.POST.get('reference_number', '')
        receipt = request.POST.get('receipt_number', '')

        requires_approval = school_settings.expense_approval_required and amount > school_settings.max_expense_amount
        try:
            Expense.objects.create(
                expense_type=expense_type,
                amount=amount,
                payee_name=payee_name,
                description=description,
                reference_number=reference,
                receipt_number=receipt,
                recorded_by=request.user,
                status='pending' if requires_approval else 'approved'
            )
            if requires_approval:
                messages.success(request, f'Expense of Ksh {amount} submitted for approval')
            else:
                messages.success(request, f'Expense of Ksh {amount} recorded successfully')
            # Notifications
            try:
                note = Notification.objects.create(message=f'Expense of Ksh {amount} recorded: {description}', created_by=request.user)
                note.recipients.add(request.user)
                admins = User.objects.filter(role__in=['site_admin', 'school_admin'])
                for a in admins:
                    note.recipients.add(a)
            except Exception:
                pass
            return redirect('expense_list')
        except Exception as e:
            messages.error(request, f'Error recording expense: {str(e)}')

    expenses = scope_queryset_to_school(request, Expense.objects.order_by('-expense_date'), 'recorded_by__school')

    # Filter by type
    expense_type = request.GET.get('type')
    if expense_type:
        expenses = expenses.filter(expense_type=expense_type)

    total_expenses = expenses.aggregate(Sum('amount'))['amount__sum'] or 0

    context = {
        'expenses': expenses,
        'total_expenses': total_expenses,
        'section': 'expenses',
        'can_record': can_record,
    }
    return render(request, 'school/accounts/expense_list.html', context)

@login_required
def financial_report(request):
    """Financial report and analytics"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    # Calculate totals
    total_invoiced = scope_queryset_to_school(request, Invoice.objects, 'student__school').aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    total_collected = scope_queryset_to_school(request, Payment.objects, 'student__school').aggregate(Sum('amount'))['amount__sum'] or 0
    total_outstanding = scope_queryset_to_school(request, StudentBalance.objects, 'student__school').aggregate(Sum('amount_due'))['amount_due__sum'] or 0
    total_expenses = scope_queryset_to_school(request, Expense.objects, 'recorded_by__school').aggregate(Sum('amount'))['amount__sum'] or 0
    
    # Monthly breakdown
    from django.db.models.functions import TruncMonth
    from django.db.models import Sum as DbSum
    
    monthly_collections = scope_queryset_to_school(request, Payment.objects.annotate(
        month=TruncMonth('payment_date')
    ), 'student__school').values('month').annotate(total=DbSum('amount')).order_by('month')
    
    monthly_expenses = scope_queryset_to_school(request, Expense.objects.annotate(
        month=TruncMonth('expense_date')
    ), 'recorded_by__school').values('month').annotate(total=DbSum('amount')).order_by('month')
    
    invoices = scope_queryset_to_school(request, Invoice.objects.select_related('student').order_by('-issue_date'), 'student__school')
    payments = scope_queryset_to_school(request, Payment.objects.select_related('student').order_by('-payment_date'), 'student__school')
    expenses = scope_queryset_to_school(request, Expense.objects.order_by('-expense_date'), 'recorded_by__school')

    # Combine all transactions into one sorted list for the report
    transactions = []
    for invoice in invoices:
        transactions.append({
            'type': 'Invoice',
            'reference': invoice.invoice_number,
            'date': invoice.issue_date,
            'party': invoice.student.get_full_name(),
            'amount': invoice.total_amount,
            'status': invoice.get_status_display(),
            'status_class': invoice.status,
        })
    for payment in payments:
        transactions.append({
            'type': 'Payment',
            'reference': payment.receipt_number,
            'date': payment.payment_date,
            'party': payment.student.get_full_name(),
            'amount': payment.amount,
            'status': 'Received',
            'status_class': 'sent',
        })
    for expense in expenses:
        transactions.append({
            'type': 'Expense',
            'reference': expense.expense_type.replace('_', ' ').title(),
            'date': expense.expense_date,
            'party': expense.payee_name,
            'amount': expense.amount,
            'status': 'Expense',
            'status_class': 'draft',
        })
    transactions.sort(key=lambda row: row['date'], reverse=True)

    context = {
        'total_invoiced': total_invoiced,
        'total_collected': total_collected,
        'total_outstanding': total_outstanding,
        'total_expenses': total_expenses,
        'monthly_collections': monthly_collections,
        'monthly_expenses': monthly_expenses,
        'invoices': invoices,
        'payments': payments,
        'expenses': expenses,
        'transactions': transactions,
    }
    return render(request, 'school/accounts/financial_report.html', context)


@login_required
@require_POST
def send_invoice(request, invoice_id):
    """Send invoice to student via email"""
    if request.user.role != 'accounts_clerk':
        return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)
    
    # Check if clerk can send invoices
    school_settings = SchoolSettings.get_current()
    if not school_settings.clerk_can_send_invoices:
        return JsonResponse({'status': 'error', 'message': 'Sending invoices is currently disabled by the school administrator.'}, status=403)
    
    try:
        invoice = get_object_or_404(Invoice, id=invoice_id)
        current_school = get_current_school(request)
        if request.user.role == 'accounts_clerk' and (not current_school or invoice.student.school_id != current_school.id):
            return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)
        student = invoice.student
        
        # Check if student has email
        if not student.email:
            return JsonResponse({
                'status': 'error',
                'message': f'Student {student.get_full_name()} does not have an email address'
            })
        
        # Prepare email content
        subject = f'Invoice {invoice.invoice_number} - School Fee'
        
        context = {
            'student': student,
            'invoice': invoice,
            'invoice_items': invoice.items.all(),
        }
        
        html_message = render_to_string('school/emails/invoice_email.html', context)
        
        # Send email
        try:
            send_mail(
                subject=subject,
                message=f'Invoice {invoice.invoice_number} for {student.get_full_name()}',
                from_email='noreply@schoolmanagement.com',
                recipient_list=[student.email],
                html_message=html_message,
                fail_silently=False,
            )
            
            # Record the send
            InvoiceSent.objects.create(
                invoice=invoice,
                sent_to=student.email,
                sent_by=request.user,
                method='email',
                status='sent'
            )
            
            # Update invoice status
            if invoice.status == 'draft':
                invoice.status = 'sent'
                invoice.save()
            
            messages.success(request, f'Invoice {invoice.invoice_number} sent to {student.get_full_name()}')
            # Notification for invoice sent
            try:
                note = Notification.objects.create(message=f'Invoice {invoice.invoice_number} sent to {student.get_full_name()}', created_by=request.user)
                note.recipients.add(request.user)
                admins = User.objects.filter(role__in=['site_admin', 'school_admin'])
                if request.user.role != 'site_admin' and current_school:
                    admins = admins.filter(school=current_school)
                for a in admins:
                    note.recipients.add(a)
            except Exception:
                pass
            return JsonResponse({
                'status': 'success',
                'message': f'Invoice sent to {student.email}'
            })
            
        except Exception as e:
            # Record the failed send
            InvoiceSent.objects.create(
                invoice=invoice,
                sent_to=student.email,
                sent_by=request.user,
                method='email',
                status='failed',
                notes=str(e)
            )
            
            return JsonResponse({
                'status': 'error',
                'message': f'Failed to send email: {str(e)}'
            })
    
    except Exception as e:
        return JsonResponse({
            'status': 'error',
            'message': f'Error: {str(e)}'
        }, status=500)

@login_required
def delete_invoice_confirm(request, invoice_id):
    """Confirmation and deletion for an invoice"""
    # allow accounts clerk and admins to delete invoices
    if request.user.role not in ['student', 'accounts_clerk', 'site_admin', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')

    if request.user.role == 'student':
        invoice = get_object_or_404(Invoice, id=invoice_id, student=request.user)
        if invoice.amount_paid < invoice.total_amount:
            messages.error(request, 'Only cleared or overpaid invoices can be deleted.')
            return redirect('student_invoices')
        if request.method == 'POST':
            invoice.delete()
            messages.success(request, 'Cleared invoice deleted.')
            return redirect('student_invoices')
        return render(request, 'school/accounts/delete_invoice_confirm.html', {'invoice': invoice})
    
    # Check if clerk can delete records
    if request.user.role == 'accounts_clerk':
        school_settings = SchoolSettings.get_current()
        if not school_settings.clerk_can_delete_records:
            messages.error(request, 'Deleting records is currently disabled by the school administrator.')
            return redirect('invoice_list')

    invoice = get_object_or_404(Invoice, id=invoice_id)
    current_school = get_current_school(request)
    if request.user.role == 'accounts_clerk' and (not current_school or invoice.student.school_id != current_school.id):
        messages.error(request, 'Access denied')
        return redirect('invoice_list')

    # Prevent deleting invoices that have payments recorded
    if invoice.payments.exists():
        messages.error(request, 'Cannot delete invoice with recorded payments.')
        return redirect('invoice_list')

    if request.method == 'POST':
        # adjust student balance
        try:
            balance = StudentBalance.objects.get(student=invoice.student)
            balance.amount_due = max(0, balance.amount_due - invoice.total_amount)
            balance.save()
        except StudentBalance.DoesNotExist:
            pass

        invoice.delete()
        messages.success(request, f'Invoice {invoice.invoice_number} deleted.')
        return redirect('invoice_list')

    context = {'invoice': invoice}
    return render(request, 'school/accounts/delete_invoice_confirm.html', context)

@login_required
def delete_payment_confirm(request, payment_id):
    """Confirmation and deletion for a payment"""
    if request.user.role not in ['accounts_clerk', 'site_admin', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    # Check if clerk can delete records
    if request.user.role == 'accounts_clerk':
        school_settings = SchoolSettings.get_current()
        if not school_settings.clerk_can_delete_records:
            messages.error(request, 'Deleting records is currently disabled by the school administrator.')
            return redirect('payment_history')

    payment = get_object_or_404(Payment, id=payment_id)
    current_school = get_current_school(request)
    if request.user.role == 'accounts_clerk' and (not current_school or not payment.student or payment.student.school_id != current_school.id):
        messages.error(request, 'Access denied')
        return redirect('payment_history')

    if request.method == 'POST':
        # Deleting a payment record should not alter the financial totals or invoice balances.
        # The payment history is kept for audit purposes without reversing the ledger.
        payment.delete()
        messages.success(request, 'Payment deleted successfully.')
        return redirect('payment_history')

    context = {'payment': payment}
    return render(request, 'school/accounts/delete_payment_confirm.html', context)

@login_required
def delete_expense_confirm(request, expense_id):
    """Confirmation and deletion for an expense"""
    if request.user.role not in ['accounts_clerk', 'site_admin', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    # Check if clerk can delete records
    if request.user.role == 'accounts_clerk':
        school_settings = SchoolSettings.get_current()
        if not school_settings.clerk_can_delete_records:
            messages.error(request, 'Deleting records is currently disabled by the school administrator.')
            return redirect('expense_list')

    expense = get_object_or_404(Expense, id=expense_id)
    current_school = get_current_school(request)
    if request.user.role == 'accounts_clerk' and (not current_school or not expense.recorded_by or expense.recorded_by.school_id != current_school.id):
        messages.error(request, 'Access denied')
        return redirect('expense_list')

    if request.method == 'POST':
        expense.delete()
        messages.success(request, 'Expense deleted successfully.')
        return redirect('expense_list')

    context = {'expense': expense}
    # Keep the expenses sidebar active on the delete confirmation page
    context['section'] = 'expenses'
    return render(request, 'school/accounts/delete_expense_confirm.html', context)

@login_required
def send_invoice_page(request, invoice_id):
    """Send invoice page with confirmation"""
    if request.user.role != 'accounts_clerk':
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    invoice = get_object_or_404(Invoice, id=invoice_id)
    current_school = get_current_school(request)
    if request.user.role == 'accounts_clerk' and (not current_school or invoice.student.school_id != current_school.id):
        messages.error(request, 'Access denied')
        return redirect('invoice_list')
    
    if request.method == 'POST':
        # Call the send_invoice function
        response = send_invoice(request, invoice_id)
        
        # Redirect after sending
        return redirect('invoice_list')
    
    context = {
        'invoice': invoice,
    }
    return render(request, 'school/accounts/send_invoice.html', context)


# User Management Views (Admin Only)
@login_required
def user_management(request):
    """List all users for admin management"""
    # Check if user is site_admin or school_admin
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')
    
    # Get all users except the current user
    current_school = get_current_school(request)
    if request.user.role == 'school_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    if request.method == 'POST' and request.POST.get('action') == 'bulk_update_class':
        target_class = request.POST.get('target_class', '').strip()
        selected_student_ids = request.POST.getlist('selected_students')

        if not target_class:
            messages.error(request, 'Please enter the class to assign to selected students.')
        elif not selected_student_ids:
            messages.error(request, 'Please select at least one student to update.')
        else:
            school_class_query = SchoolClass.objects.filter(name__iexact=target_class)
            if current_school:
                school_class_query = school_class_query.filter(school=current_school)
            else:
                school_class_query = school_class_query.filter(school__isnull=True)
            school_class = school_class_query.first()
            if not school_class:
                messages.error(request, f'Class "{target_class}" is not registered. Add it in System Settings first.')
            else:
                students_qs = users_for_request(request).filter(id__in=selected_student_ids, role='student')
                if current_school:
                    students_qs = students_qs.filter(school=current_school)
                update_count = students_qs.update(class_name=school_class.name)
                if update_count:
                    messages.success(request, f'{update_count} selected student(s) were updated to {school_class.name}.')
                else:
                    messages.warning(request, 'No students were updated. Please confirm the selected students are visible in the current list.')

        redirect_url = request.path + '?role=student'
        class_name_filter = request.POST.get('class_name_filter', '').strip()
        if class_name_filter:
            redirect_url += f'&class_name={class_name_filter}'
        return redirect(redirect_url)

    users = users_for_request(request).exclude(id=request.user.id).order_by('first_name')

    if request.user.role == 'school_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')
    
    # Default to student list on landing, while still allowing other roles explicitly
    role_filter = request.GET.get('role', 'student')
    if role_filter:
        users = users.filter(role=role_filter)
    
    # Search by name or username
    search_query = request.GET.get('q')
    if search_query:
        users = users.filter(
            Q(first_name__icontains=search_query) |
            Q(last_name__icontains=search_query) |
            Q(username__icontains=search_query) |
            Q(email__icontains=search_query)
        )

    admission_number_filter = request.GET.get('admission_number', '').strip()
    class_name_filter = request.GET.get('class_name', '').strip()
    stream_filter = request.GET.get('stream', '').strip()
    subject_filter = request.GET.get('subject', '').strip()
    status_filter = request.GET.get('status', '').strip()
    class_teacher_filter = request.GET.get('class_teacher', '').strip()
    transport_mode_filter = request.GET.get('transport_mode', '').strip()
    transport_route_filter = request.GET.get('transport_route', '').strip()

    if admission_number_filter:
        users = users.filter(admission_number__icontains=admission_number_filter)
    if class_name_filter:
        users = users.filter(class_name=class_name_filter)
    if stream_filter:
        class_names_with_stream = SchoolClass.objects.filter(streams__name=stream_filter)
        if current_school:
            class_names_with_stream = class_names_with_stream.filter(school=current_school)
        class_names_with_stream = class_names_with_stream.values_list('name', flat=True)
        users = users.filter(class_name__in=class_names_with_stream)
    if subject_filter:
        users = users.filter(teacher_subjects__icontains=subject_filter)
    if status_filter:
        if status_filter == 'active':
            users = users.filter(is_active=True)
        elif status_filter == 'suspended':
            users = users.filter(is_active=False)
    if class_teacher_filter:
        if class_teacher_filter == 'yes':
            users = users.filter(is_class_teacher=True)
        elif class_teacher_filter == 'no':
            users = users.filter(is_class_teacher=False)
    if transport_mode_filter:
        users = users.filter(transport_mode__icontains=transport_mode_filter)
    if transport_route_filter:
        users = users.filter(transport_route__icontains=transport_route_filter)

    users_count = users.count()
    role_categories = [
        {'role': 'student', 'label': 'Students', 'description': 'All enrolled students on the system.'},
        {'role': 'teacher', 'label': 'Teachers', 'description': 'All teaching staff with accounts.'},
        {'role': 'accounts_clerk', 'label': 'Accounts Clerks', 'description': 'Financial support staff who manage invoices and payments.'},
        {'role': 'hod_academics', 'label': 'HOD Academics', 'description': 'Heads of academic departments.'},
        {'role': 'hod_sports', 'label': 'HOD Sports', 'description': 'Sports department heads.'},
        {'role': 'hod_counselling', 'label': 'HOD Counselling', 'description': 'Guidance and counselling heads.'},
    ]
    category_cards = []
    for category in role_categories:
        role_qs = User.objects.exclude(id=request.user.id).filter(role=category['role'])
        if current_school:
            role_qs = role_qs.filter(school=current_school)
        count = role_qs.count()
        category_cards.append({
            'role': category['role'],
            'label': category['label'],
            'description': category['description'],
            'count': count,
        })

    student_streams = {}
    if role_filter == 'student':
        class_to_streams = {}
        class_stream_qs = SchoolClass.objects.prefetch_related('streams').all()
        if current_school:
            class_stream_qs = class_stream_qs.filter(school=current_school)
        for school_class in class_stream_qs:
            streams = [stream.name for stream in school_class.streams.all()]
            class_to_streams[school_class.name] = ', '.join(streams) if streams else 'No stream'

        for student in users:
            student.stream_name = class_to_streams.get(student.class_name, 'No stream')

    class_choices_qs = SchoolClass.objects.all()
    if current_school:
        class_choices_qs = class_choices_qs.filter(school=current_school)
    class_choices = class_choices_qs.values_list('name', flat=True).distinct().order_by('name')
    stream_choices = Stream.objects.all()
    if current_school:
        stream_choices = stream_choices.filter(school_class__school=current_school)
    stream_choices = stream_choices.values_list('name', flat=True).distinct().order_by('name')
    subject_choices = Subject.objects.values_list('name', flat=True).distinct().order_by('name')

    context = {
        'users': users,
        'users_count': users_count,
        'search_query': search_query,
        'role_filter': role_filter,
        'category_cards': category_cards,
        'admission_number_filter': admission_number_filter,
        'class_name_filter': class_name_filter,
        'stream_filter': stream_filter,
        'subject_filter': subject_filter,
        'status_filter': status_filter,
        'class_teacher_filter': class_teacher_filter,
        'transport_mode_filter': transport_mode_filter,
        'transport_route_filter': transport_route_filter,
        'class_choices': class_choices,
        'stream_choices': stream_choices,
        'subject_choices': subject_choices,
        'role_choices': User.ROLE_CHOICES,
    }
    return render(request, 'school/user_management.html', context)


@login_required
def register_user_select(request):
    """Show role selection cards for user registration."""
    if request.user.role not in ['site_admin', 'school_admin'] and not request.user.is_superuser:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')
    
    return render(request, 'school/register_user_select.html')


@csrf_protect
@ensure_csrf_cookie
@login_required
def register_user(request):
    """Allow admins to register new Teacher or Student accounts."""
    if request.user.role not in ['site_admin', 'school_admin'] and not request.user.is_superuser:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if request.user.role == 'school_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    class_qs = SchoolClass.objects.order_by('name')
    department_qs = Department.objects.order_by('name')
    stream_qs = Stream.objects.order_by('name')
    if current_school:
        class_qs = class_qs.filter(school=current_school)
        department_qs = department_qs.filter(school=current_school)
        stream_qs = stream_qs.filter(school_class__school=current_school)

    registered_class_names = list(class_qs.values_list('name', flat=True))
    classes = registered_class_names if registered_class_names else [
        'Grade 1', 'Grade 2', 'Grade 3', 'Grade 4', 'Grade 5', 'Grade 6',
        'Grade 7', 'Grade 8', 'Form 1', 'Form 2', 'Form 3', 'Form 4'
    ]
    departments = list(department_qs.values_list('name', flat=True))
    streams = list(stream_qs.values_list('name', flat=True).distinct())

    selected_role = request.POST.get('role') or request.GET.get('role', 'student')
    mode = request.POST.get('mode') or request.GET.get('mode', 'individual')

    def generate_username(first_name, last_name, existing_usernames=None):
        base = f"{first_name}.{last_name}".lower()
        base = re.sub(r'[^a-z0-9_.-]', '', base)
        if not base:
            base = 'student'
        candidate = base
        i = 1
        if existing_usernames is not None:
            while candidate in existing_usernames:
                candidate = f"{base}{i}"
                i += 1
        else:
            while User.objects.filter(username=candidate).exists():
                candidate = f"{base}{i}"
                i += 1
        return candidate

    def send_async_email(subject, message, recipient_list):
        def _send():
            try:
                send_mail(subject, message, None, recipient_list, fail_silently=True)
            except Exception:
                pass
        threading.Thread(target=_send, daemon=True).start()

    def normalize_csv_key(key):
        if key is None:
            return None
        normalized = re.sub(r'\s+', '_', key.strip().lower())
        aliases = {
            'admission no': 'admission_number',
            'admission_no': 'admission_number',
            'admissionnumber': 'admission_number',
            'admission': 'admission_number',
            'student_id': 'admission_number',
            'class': 'class_name',
            'grade': 'class_name',
            'form': 'class_name',
            'stream': 'class_name',
            'birth_cert_no': 'birth_certificate_number',
            'birth_cert_number': 'birth_certificate_number',
            'birth_certificate_no': 'birth_certificate_number',
            'dob': 'date_of_birth',
            'parent_phone_number': 'parent_phone',
            'parent_tel': 'parent_phone',
            'parent_mobile': 'parent_phone',
            'parent_email_address': 'parent_email',
            'parent_email_address': 'parent_email',
            'parent_name': 'parent_name',
            'parent_id': 'parent_id_number',
            'parent_id_no': 'parent_id_number',
            'parent_id_number': 'parent_id_number',
            'transport_mode': 'transport_mode',
            'route': 'transport_route',
            'transport_route': 'transport_route',
            'pickup_point': 'transport_pickup_point',
            'transport_pickup_point': 'transport_pickup_point',
            'transport_contact_name': 'transport_contact_name',
            'transport_contact_phone': 'transport_contact_phone',
            'gender': 'gender',
            'sex': 'gender',
            'pathway': 'pathway',
            'career_pathway': 'pathway',
            'teacher_subjects': 'teacher_subjects',
            'subjects': 'teacher_subjects',
            'is_class_teacher': 'is_class_teacher',
            'class_teacher_of': 'class_teacher_of',
            'class_teacher_stream': 'class_teacher_stream',
            'username': 'username',
            'password': 'password',
            'email_address': 'email',
            'email_address': 'email',
        }
        return aliases.get(normalized, normalized)

    if request.method == 'POST':
        role = request.POST.get('role', 'student')
        mode = request.POST.get('mode', 'individual')
        if request.user.role == 'school_admin' and role in ['site_admin', 'school_admin']:
            messages.error(request, 'You may not create school-level admin accounts. Contact a site admin.')
            return redirect('register_user_select')
        teacher_subjects = request.POST.get('teacher_subjects', '').strip()
        is_class_teacher = request.POST.get('is_class_teacher') == 'on'
        class_teacher_of = request.POST.get('class_teacher_of', '').strip()

        # Bulk upload preview step: parse uploaded CSV and show confirmation preview
        if role in ['student', 'teacher'] and mode == 'bulk' and 'confirm' not in request.POST:
            uploaded_file = request.FILES.get('bulk_file')
            if not uploaded_file:
                messages.error(request, 'Please choose a CSV file to upload.')
            else:
                try:
                    file_data = uploaded_file.read().decode('utf-8-sig')
                    reader = csv.DictReader(io.StringIO(file_data))
                except Exception as e:
                    messages.error(request, f'Unable to read upload file. {str(e)}')
                    reader = None

                rows = []
                if reader:
                    for i, row in enumerate(reader, start=1):
                        cleaned = {}
                        for k, v in row.items():
                            normalized_key = normalize_csv_key(k)
                            if normalized_key is None:
                                continue
                            cleaned[normalized_key] = (v.strip() if isinstance(v, str) else v)
                        cleaned['row_number'] = i
                        rows.append(cleaned)

                if not rows:
                    messages.error(request, 'Uploaded CSV contains no rows.')
                else:
                    # Validate rows before showing preview - optimize by batching database queries
                    validation_errors = []
                    if role == 'student':
                        # Pre-fetch all class names and existing admission numbers for this school
                        all_classes = {name.lower() for name in SchoolClass.objects.all().values_list('name', flat=True)}
                        if current_school:
                            all_classes = {name.lower() for name in SchoolClass.objects.filter(school=current_school).values_list('name', flat=True)}
                        admission_filter = User.objects.filter(role='student', admission_number__isnull=False)
                        if current_school:
                            admission_filter = admission_filter.filter(school=current_school)
                        else:
                            admission_filter = admission_filter.filter(school__isnull=True)
                        existing_admission_numbers = {
                            admission.lower() for admission in admission_filter.values_list('admission_number', flat=True)
                            if admission
                        }
                        
                        for idx, row in enumerate(rows, start=1):
                            first_name = row.get('first_name', '').strip()
                            last_name = row.get('last_name', '').strip()
                            admission_number = row.get('admission_number', '').strip()
                            class_name = row.get('class_name', '').strip()
                            birth_certificate_number = row.get('birth_certificate_number', '').strip()
                            parent_name = row.get('parent_name', '').strip()
                            parent_phone = row.get('parent_phone', '').strip()
                            parent_email = row.get('parent_email', '').strip()
                            
                            missing_fields = []
                            row_errors = []
                            if not first_name:
                                missing_fields.append('first_name')
                            if not last_name:
                                missing_fields.append('last_name')
                            if not admission_number:
                                missing_fields.append('admission_number')
                            if not class_name:
                                missing_fields.append('class_name')
                            if not birth_certificate_number:
                                missing_fields.append('birth_certificate_number')
                            if not parent_name:
                                missing_fields.append('parent_name')
                            if not parent_phone:
                                missing_fields.append('parent_phone')
                            if not parent_email:
                                missing_fields.append('parent_email')
                            
                            if missing_fields:
                                missing_message = f'Missing required fields: {", ".join(missing_fields)}'
                                validation_errors.append({
                                    'row': idx,
                                    'error': f'Row {idx}: {missing_message}'
                                })
                                row_errors.append(missing_message)
                            
                            # Use cached class names instead of querying for each row
                            if class_name and class_name.lower() not in all_classes:
                                class_message = f'Class "{class_name}" is not registered.'
                                validation_errors.append({
                                    'row': idx,
                                    'error': f'Row {idx}: {class_message}'
                                })
                                row_errors.append(class_message)
                            
                            # Use cached admission numbers instead of querying for each row
                            if admission_number and admission_number.lower() in existing_admission_numbers:
                                admission_message = f'Admission number {admission_number} already exists in the system.'
                                validation_errors.append({
                                    'row': idx,
                                    'error': f'Row {idx}: {admission_message}'
                                })
                                row_errors.append(admission_message)
                            
                            row['row_errors'] = row_errors
                            row['has_error'] = bool(row_errors)
                    
                    elif role == 'teacher':
                        for idx, row in enumerate(rows, start=1):
                            first_name = row.get('first_name', '').strip()
                            last_name = row.get('last_name', '').strip()
                            email = row.get('email', '').strip()
                            department = row.get('department', '').strip()
                            class_teacher_flag = str(row.get('is_class_teacher', '')).strip().lower() in ['yes', 'true', '1', 'on']
                            class_teacher_of = row.get('class_teacher_of', '').strip()
                            
                            missing_fields = []
                            row_errors = []
                            if not first_name:
                                missing_fields.append('first_name')
                            if not last_name:
                                missing_fields.append('last_name')
                            if not email:
                                missing_fields.append('email')
                            
                            if missing_fields:
                                error_message = f'Row {idx}: Missing required fields: {", ".join(missing_fields)}'
                                validation_errors.append({
                                    'row': idx,
                                    'missing_fields': missing_fields,
                                    'error': error_message
                                })
                                row_errors.append(error_message)

                            if department:
                                department_query = Department.objects.filter(name__iexact=department)
                                if current_school:
                                    department_query = department_query.filter(Q(school=current_school) | Q(school__isnull=True))
                                else:
                                    department_query = department_query.filter(school__isnull=True)
                                if not department_query.exists():
                                    department_message = f'Department "{department}" is not registered.'
                                    validation_errors.append({'row': idx, 'error': f'Row {idx}: {department_message}'})
                                    row_errors.append(department_message)

                            if class_teacher_flag and not class_teacher_of:
                                class_teacher_message = 'If is_class_teacher is set, class_teacher_of must also be provided.'
                                validation_errors.append({'row': idx, 'error': f'Row {idx}: {class_teacher_message}'})
                                row_errors.append(class_teacher_message)

                            if class_teacher_flag and class_teacher_of:
                                class_teacher_query = SchoolClass.objects.filter(name__iexact=class_teacher_of)
                                if current_school:
                                    class_teacher_query = class_teacher_query.filter(Q(school=current_school) | Q(school__isnull=True))
                                else:
                                    class_teacher_query = class_teacher_query.filter(school__isnull=True)
                                if not class_teacher_query.exists():
                                    class_teacher_message = f'Class teacher assignment "{class_teacher_of}" is not a registered class.'
                                    validation_errors.append({'row': idx, 'error': f'Row {idx}: {class_teacher_message}'})
                                    row_errors.append(class_teacher_message)

                            row['row_errors'] = row_errors
                            row['has_error'] = bool(row_errors)
                    
                    invalid_row_count = sum(1 for row in rows if row.get('has_error'))
                    valid_row_count = len(rows) - invalid_row_count
                    payload = base64.b64encode(json.dumps(rows).encode('utf-8')).decode('ascii')
                    preview_context = {
                        'rows': rows,
                        'role': role,
                        'mode': mode,
                        'rows_payload': payload,
                        'valid_row_count': valid_row_count,
                        'invalid_row_count': invalid_row_count,
                    }
                    if invalid_row_count:
                        preview_context['validation_errors'] = [
                            {'error': 'Some rows contain invalid data and will be skipped. Confirm to register valid rows.'}
                        ]
                    return render(request, 'school/register_bulk_preview.html', preview_context)

        if role == 'student' and mode == 'bulk':
            created = 0
            validation_errors = []

            # If this is the confirmation POST, the rows are passed in rows_payload
            if 'confirm' in request.POST and request.POST.get('rows_payload'):
                try:
                    payload = request.POST.get('rows_payload')
                    rows = json.loads(base64.b64decode(payload).decode('utf-8'))
                except Exception as e:
                    messages.error(request, f'Unable to decode uploaded data: {str(e)}')
                    rows = []
            else:
                uploaded_file = request.FILES.get('bulk_file')
                if not uploaded_file:
                    messages.error(request, 'Please choose a CSV file containing student records.')
                    rows = []
                else:
                    try:
                        file_data = uploaded_file.read().decode('utf-8-sig')
                        reader = csv.DictReader(io.StringIO(file_data))
                        rows = []
                        for row in reader:
                            cleaned = {}
                            for k, v in row.items():
                                normalized_key = normalize_csv_key(k)
                                if normalized_key is None:
                                    continue
                                cleaned[normalized_key] = (v.strip() if isinstance(v, str) else v)
                            rows.append(cleaned)
                    except Exception as e:
                        messages.error(request, f'Unable to read upload file. {str(e)}')
                        rows = []

            valid_rows = []
            skipped_rows = 0
            skipped_details = []

            if current_school:
                all_classes = {name.lower() for name in SchoolClass.objects.filter(school=current_school).values_list('name', flat=True)}
            else:
                all_classes = {name.lower() for name in SchoolClass.objects.values_list('name', flat=True)}
            admission_filter = User.objects.filter(role='student', admission_number__isnull=False)
            if current_school:
                admission_filter = admission_filter.filter(school=current_school)
            else:
                admission_filter = admission_filter.filter(school__isnull=True)
            existing_student_admissions = {
                admission.lower() for admission in admission_filter.values_list('admission_number', flat=True)
                if admission
            }
            existing_usernames = {username for username in User.objects.values_list('username', flat=True) if username}
            class_teacher_map = {}
            teacher_query = User.objects.filter(role='teacher', is_class_teacher=True)
            if request.user.role == 'school_admin' and current_school:
                teacher_query = teacher_query.filter(school=current_school)
            for teacher in teacher_query:
                if teacher.class_teacher_of:
                    class_teacher_map.setdefault(teacher.class_teacher_of.strip().lower(), []).append(teacher)

            if rows:
                for idx, row in enumerate(rows, start=1):
                    first_name = row.get('first_name', '').strip()
                    last_name = row.get('last_name', '').strip()
                    admission_number = row.get('admission_number', '').strip()
                    class_name = row.get('class_name', '').strip()
                    birth_certificate_number = row.get('birth_certificate_number', '').strip()
                    parent_name = row.get('parent_name', '').strip()
                    parent_phone = row.get('parent_phone', '').strip()
                    parent_email = row.get('parent_email', '').strip()
                    password = row.get('password', '').strip()

                    invalid = False
                    reason = None
                    if not first_name or not last_name or not admission_number or not class_name or not birth_certificate_number or not parent_name or not parent_phone or not parent_email:
                        invalid = True
                        reason = 'Missing one or more required student fields.'
                    elif class_name and class_name.lower() not in all_classes:
                        invalid = True
                        reason = f'Class "{class_name}" is not registered.'
                    elif admission_number and admission_number.lower() in existing_student_admissions:
                        invalid = True
                        reason = f'Admission number {admission_number} already exists.'
                    else:
                        if not password:
                            password = 'Student123!'
                        if password == admission_number:
                            invalid = True
                            reason = 'Password must not match admission number.'

                    if invalid:
                        skipped_rows += 1
                        skipped_details.append({
                            'row': idx,
                            'admission_number': admission_number,
                            'reason': reason or 'Invalid row data.'
                        })
                        continue

                    existing_student_admissions.add(admission_number.lower())
                    row['password'] = password
                    row['_original_row'] = idx
                    valid_rows.append(row)

            if rows:
                payload = base64.b64encode(json.dumps(rows).encode('utf-8')).decode('ascii')
            else:
                payload = ''

            if valid_rows:
                balances_to_create = []
                student_users_to_create = []
                student_rows = []
                pending_emails = []

                for row in valid_rows:
                    first_name = row.get('first_name', '').strip()
                    last_name = row.get('last_name', '').strip()
                    admission_number = row.get('admission_number', '').strip()
                    class_name = row.get('class_name', '').strip()
                    birth_certificate_number = row.get('birth_certificate_number', '').strip()
                    gender = row.get('gender', '').strip()
                    pathway = row.get('pathway', '').strip()
                    date_of_birth = row.get('date_of_birth', '').strip()
                    parent_name = row.get('parent_name', '').strip()
                    parent_id_number = row.get('parent_id_number', '').strip()
                    parent_phone = row.get('parent_phone', '').strip()
                    parent_email = row.get('parent_email', '').strip()
                    username = row.get('username', '').strip()
                    password = row.get('password', '').strip()

                    if not password:
                        password = 'Student123!'

                    if username:
                        if username in existing_usernames:
                            username = generate_username(first_name, last_name, existing_usernames=existing_usernames)
                    else:
                        username = generate_username(first_name, last_name, existing_usernames=existing_usernames)
                    existing_usernames.add(username)

                    parsed_dob = None
                    if date_of_birth:
                        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
                            try:
                                parsed_dob = datetime.strptime(date_of_birth, fmt).date()
                                break
                            except Exception:
                                continue

                    user = User(
                        username=username,
                        password=make_password(password),
                        first_name=first_name,
                        last_name=last_name,
                        email=parent_email,
                        role='student',
                        department='',
                        class_name=class_name,
                        admission_number=admission_number,
                        birth_certificate_number=birth_certificate_number,
                        gender=gender,
                        pathway=pathway,
                        date_of_birth=parsed_dob,
                        parent_name=parent_name,
                        parent_id_number=parent_id_number,
                        parent_phone=parent_phone,
                        parent_email=parent_email,
                        parent_address=row.get('parent_address', '').strip(),
                        transport_mode=row.get('transport_mode', '').strip(),
                        transport_route=row.get('transport_route', '').strip(),
                        transport_pickup_point=row.get('transport_pickup_point', '').strip(),
                        transport_contact_name=row.get('transport_contact_name', '').strip(),
                        transport_contact_phone=row.get('transport_contact_phone', '').strip(),
                        school=(current_school if request.user.role == 'school_admin' else None),
                    )
                    student_users_to_create.append(user)
                    student_rows.append((row, class_name, first_name, last_name, admission_number))
                    if parent_email:
                        pending_emails.append((parent_email, parent_name, first_name, last_name, username, password))

                with transaction.atomic():
                    try:
                        created_student_users = User.objects.bulk_create(student_users_to_create)
                        created += len(created_student_users)
                    except Exception as e:
                        messages.error(request, f'Unable to create student accounts: {e}')
                        created_student_users = []

                    if created_student_users:
                        for student_user in created_student_users:
                            balances_to_create.append(StudentBalance(student=student_user))

                        if balances_to_create:
                            StudentBalance.objects.bulk_create(balances_to_create)

                        for row, class_name, first_name, last_name, admission_number in student_rows:
                            if class_name:
                                teachers = class_teacher_map.get(class_name.strip().lower(), [])
                                if teachers:
                                    note = Notification.objects.create(
                                        message=f'New student admitted to {class_name}: {first_name} {last_name} ({admission_number}).',
                                        created_by=request.user
                                    )
                                    note.recipients.add(*teachers)

                if created:
                    for parent_email, parent_name, first_name, last_name, username, password in pending_emails:
                        send_async_email(
                            'Welcome to the School Portal',
                            f"Hello {parent_name},\n\nA student account has been created for {first_name} {last_name}.\nUsername: {username}\nPassword: {password}\n\nPlease login at the school portal and change the password.",
                            [parent_email]
                        )

                    try:
                        note = Notification.objects.create(
                            message=f'{created} students registered by {request.user.get_full_name()}',
                            created_by=request.user
                        )
                        note.recipients.add(request.user)
                        admins = User.objects.filter(role__in=['site_admin', 'school_admin'])
                        note.recipients.add(*admins)
                    except Exception:
                        pass
                    messages.success(request, f'{created} students registered successfully.')
                    if skipped_rows:
                        # store a capped list of skipped rows in session for invalid row reporting
                        try:
                            request.session['bulk_skipped_rows'] = skipped_details[:50]
                            request.session.modified = True
                        except Exception:
                            pass
                        messages.warning(request, f'{skipped_rows} rows were skipped due to invalid data. Review them below.')
                        return redirect('/admins/users/bulk-upload-invalid-rows/')
                    return redirect('user_management')

            if skipped_rows and not valid_rows:
                try:
                    request.session['bulk_skipped_rows'] = skipped_details[:50]
                    request.session.modified = True
                except Exception:
                    pass
                return redirect('/admins/users/bulk-upload-invalid-rows/')

        elif role == 'teacher' and mode == 'bulk':
            created = 0
            errors = []
            rows = []
            skipped_rows = 0
            skipped_details = []

            if 'confirm' in request.POST and request.POST.get('rows_payload'):
                try:
                    payload = request.POST.get('rows_payload')
                    rows = json.loads(base64.b64decode(payload).decode('utf-8'))
                except Exception as e:
                    messages.error(request, f'Unable to decode uploaded data: {str(e)}')
                    rows = []
            else:
                uploaded_file = request.FILES.get('bulk_file')
                if not uploaded_file:
                    messages.error(request, 'Please choose a CSV file containing teacher records.')
                else:
                    try:
                        file_data = uploaded_file.read().decode('utf-8-sig')
                        reader = csv.DictReader(io.StringIO(file_data))
                        for raw_row in reader:
                            cleaned = {}
                            for k, v in raw_row.items():
                                normalized_key = normalize_csv_key(k)
                                if normalized_key is None:
                                    continue
                                cleaned[normalized_key] = (v.strip() if isinstance(v, str) else v)
                            rows.append(cleaned)
                    except Exception as e:
                        messages.error(request, f'Unable to read upload file. {str(e)}')

            valid_rows = []
            if current_school:
                all_classes = {name.lower() for name in SchoolClass.objects.filter(school=current_school).values_list('name', flat=True)}
                valid_departments = {name.lower() for name in Department.objects.filter(Q(school=current_school) | Q(school__isnull=True)).values_list('name', flat=True)}
            else:
                all_classes = {name.lower() for name in SchoolClass.objects.values_list('name', flat=True)}
                valid_departments = {name.lower() for name in Department.objects.values_list('name', flat=True)}
            existing_usernames = {username for username in User.objects.values_list('username', flat=True) if username}
            if rows:
                for idx, row in enumerate(rows, start=1):
                    first_name = row.get('first_name', '').strip()
                    last_name = row.get('last_name', '').strip()
                    email = row.get('email', '').strip()
                    department = row.get('department', '').strip()
                    username = row.get('username', '').strip()
                    password = row.get('password', '').strip()
                    subjects = row.get('teacher_subjects', row.get('subjects', '')).strip()
                    class_teacher_flag = str(row.get('is_class_teacher', '')).strip().lower() in ['yes', 'true', '1', 'on']
                    class_teacher_of = row.get('class_teacher_of', '').strip()
                    class_teacher_stream = row.get('class_teacher_stream', '').strip()

                    if not first_name or not last_name or not email:
                        errors.append(f'Row {idx}: Missing required teacher fields (first_name, last_name, email).')
                        skipped_rows += 1
                        skipped_details.append({'row': idx, 'reason': 'Missing required teacher fields.'})
                        continue

                    if department and department.lower() not in valid_departments:
                        errors.append(f'Row {idx}: Department "{department}" is not registered.')
                        skipped_rows += 1
                        skipped_details.append({'row': idx, 'reason': f'Department "{department}" is not registered.'})
                        continue

                    if class_teacher_flag and not class_teacher_of:
                        errors.append(f'Row {idx}: If is_class_teacher is set, class_teacher_of must also be provided.')
                        skipped_rows += 1
                        skipped_details.append({'row': idx, 'reason': 'Class teacher assignment is incomplete.'})
                        continue

                    if class_teacher_flag and class_teacher_of and class_teacher_of.lower() not in all_classes:
                        errors.append(f'Row {idx}: Class teacher assignment "{class_teacher_of}" is not a registered class.')
                        skipped_rows += 1
                        skipped_details.append({'row': idx, 'reason': f'Class teacher assignment "{class_teacher_of}" is not a registered class.'})
                        continue

                    if username and username in existing_usernames:
                        username = generate_username(first_name, last_name, existing_usernames=existing_usernames)
                    if not username:
                        username = generate_username(first_name, last_name, existing_usernames=existing_usernames)
                    existing_usernames.add(username)

                    if not password:
                        password = 'Teacher123!'

                    row['_original_row'] = idx
                    row['username'] = username
                    row['password'] = password
                    valid_rows.append(row)

            if valid_rows:
                with transaction.atomic():
                    teacher_users_to_create = []
                    teacher_rows = []
                    for row in valid_rows:
                        idx = row.get('_original_row')
                        first_name = row.get('first_name', '').strip()
                        last_name = row.get('last_name', '').strip()
                        email = row.get('email', '').strip()
                        department = row.get('department', '').strip()
                        username = row.get('username', '').strip()
                        password = row.get('password', '').strip()
                        subjects = row.get('teacher_subjects', row.get('subjects', '')).strip()
                        class_teacher_flag = str(row.get('is_class_teacher', '')).strip().lower() in ['yes', 'true', '1', 'on']
                        class_teacher_of = row.get('class_teacher_of', '').strip()
                        class_teacher_stream = row.get('class_teacher_stream', '').strip()

                        teacher_users_to_create.append(User(
                            username=username,
                            password=make_password(password),
                            first_name=first_name,
                            last_name=last_name,
                            email=email,
                            role='teacher',
                            department=department if department else '',
                            teacher_subjects=subjects,
                            is_class_teacher=class_teacher_flag,
                            class_teacher_of=(class_teacher_of if class_teacher_flag else ''),
                            class_teacher_stream=(class_teacher_stream if class_teacher_flag else ''),
                            school=(current_school if request.user.role == 'school_admin' else None),
                        ))
                        teacher_rows.append((idx, row))

                    try:
                        created_teacher_users = User.objects.bulk_create(teacher_users_to_create)
                        created += len(created_teacher_users)
                    except Exception as e:
                        messages.error(request, f'Unable to create teacher accounts: {e}')
                        created_teacher_users = []

                    for idx, row in teacher_rows[len(created_teacher_users):]:
                        skipped_rows += 1
                        skipped_details.append({'row': idx, 'reason': 'Error creating teacher account.'})

            if created:
                try:
                    note = Notification.objects.create(
                        message=f'{created} teachers registered by {request.user.get_full_name()}',
                        created_by=request.user
                    )
                    note.recipients.add(request.user)
                    admins = User.objects.filter(role__in=['site_admin', 'school_admin'])
                    note.recipients.add(*admins)
                except Exception:
                    pass
                messages.success(request, f'{created} teachers registered successfully.')

            if skipped_rows:
                try:
                    request.session['bulk_skipped_rows'] = skipped_details[:50]
                    request.session.modified = True
                except Exception:
                    pass
                messages.warning(request, f'{skipped_rows} teacher rows were skipped due to invalid data. Review them below.')
                return redirect('/admins/users/bulk-upload-invalid-rows/')

            if errors:
                for error in errors:
                    messages.error(request, error)
            if created and not errors:
                return redirect('user_management')
        else:
            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            username = request.POST.get('username', '').strip()
            email = request.POST.get('email', '').strip()
            password = request.POST.get('password', '').strip()
            password_provided = bool(password)
            if role == 'accounts_clerk':
                department = request.POST.get('accounts_clerk_department', '').strip()
            else:
                department = request.POST.get('department', '').strip()

            student_fields = {
                'admission_number': request.POST.get('admission_number', '').strip(),
                'class_name': request.POST.get('class_name', '').strip(),
                'birth_certificate_number': request.POST.get('birth_certificate_number', '').strip(),
                'date_of_birth': request.POST.get('date_of_birth', '').strip(),
                'gender': request.POST.get('gender', '').strip(),
                'pathway': request.POST.get('pathway', '').strip(),
                'parent_name': request.POST.get('parent_name', '').strip(),
                'parent_id_number': request.POST.get('parent_id_number', '').strip(),
                'parent_phone': request.POST.get('parent_phone', '').strip(),
                'parent_email': request.POST.get('parent_email', '').strip(),
                'parent_address': request.POST.get('parent_address', '').strip(),
                'transport_mode': request.POST.get('transport_mode', '').strip(),
                'transport_route': request.POST.get('transport_route', '').strip(),
                'transport_pickup_point': request.POST.get('transport_pickup_point', '').strip(),
                'transport_contact_name': request.POST.get('transport_contact_name', '').strip(),
                'transport_contact_phone': request.POST.get('transport_contact_phone', '').strip(),
            }
            teacher_subjects = request.POST.get('teacher_subjects', '').strip()
            class_teacher_of = request.POST.get('class_teacher_of', '').strip()
            class_teacher_stream = request.POST.get('class_teacher_stream', '').strip()

            # Default accounts clerk department when the clerk role is selected.
            if role == 'accounts_clerk':
                if not department:
                    department = 'Accounts Office'
                Department.objects.get_or_create(name__iexact=department, school=current_school, defaults={'name': department, 'school': current_school})

            validation_error = False

            if role == 'teacher' and teacher_subjects:
                registered_subjects = {subject.name.lower() for subject in Subject.objects.all()}
                missing_subjects = [subject for subject in teacher_subjects.split(',') if subject.strip() and subject.strip().lower() not in registered_subjects]
                if missing_subjects:
                    messages.error(request, f'Subject(s) not registered: {", ".join(subject.strip() for subject in missing_subjects)}. Register them before adding this teacher.')
                    validation_error = True

            # Basic name validation
            if not first_name or not last_name:
                messages.error(request, 'Please enter first name and last name.')
                validation_error = True

            # Student-specific checks
            if role == 'student':
                admission_filter = User.objects.filter(admission_number=student_fields['admission_number'])
                if current_school:
                    admission_filter = admission_filter.filter(school=current_school)
                else:
                    admission_filter = admission_filter.filter(school__isnull=True)
                if admission_filter.exists():
                    messages.error(request, 'A student with this admission number already exists for this school.')
                    validation_error = True
            if role == 'student' and (not student_fields['admission_number'] or not student_fields['class_name'] or not student_fields['birth_certificate_number']):
                messages.error(request, 'Please fill in all required student fields when registering a student.')
                validation_error = True
            if role == 'student' and student_fields['class_name']:
                student_class_query = SchoolClass.objects.filter(name__iexact=student_fields['class_name'])
                if current_school:
                    student_class_query = student_class_query.filter(Q(school=current_school) | Q(school__isnull=True))
                else:
                    student_class_query = student_class_query.filter(school__isnull=True)
                if not student_class_query.exists():
                    messages.error(request, f'Student class "{student_fields["class_name"]}" is not registered. Add the class in System Settings first.')
                    validation_error = True
            if role in ['teacher', 'hod_academics', 'hod_sports', 'hod_counselling'] and department:
                department_query = Department.objects.filter(name__iexact=department)
                if current_school:
                    department_query = department_query.filter(Q(school=current_school) | Q(school__isnull=True))
                else:
                    department_query = department_query.filter(school__isnull=True)
                if not department_query.exists():
                    messages.error(request, f'Department "{department}" is not registered. Add the department in System Settings first.')
                    validation_error = True
            if role == 'teacher' and request.POST.get('is_class_teacher') == 'on' and not class_teacher_of:
                messages.error(request, 'Please select the class the teacher leads when class teacher is enabled.')
                validation_error = True
            if role == 'teacher' and request.POST.get('is_class_teacher') == 'on' and class_teacher_of:
                class_teacher_query = SchoolClass.objects.filter(name__iexact=class_teacher_of)
                if current_school:
                    class_teacher_query = class_teacher_query.filter(Q(school=current_school) | Q(school__isnull=True))
                else:
                    class_teacher_query = class_teacher_query.filter(school__isnull=True)
                if not class_teacher_query.exists():
                    messages.error(request, f'Class teacher assignment "{class_teacher_of}" is not registered.')
                    validation_error = True

            # Username: optional, but must be unique if provided. If omitted, auto-generate a unique username.
            if username:
                if User.objects.filter(username=username).exists():
                    messages.error(request, 'That username is already taken. Please choose a different username.')
                    validation_error = True
            else:
                username = generate_username(first_name, last_name)

            # Password: if not provided, create a sensible default.
            # IMPORTANT: Never use admission_number as password
            if not password:
                if role == 'student':
                    password = 'Student123!'
                elif role == 'accounts_clerk':
                    password = 'Clerk123!'
                elif role.startswith('hod_'):
                    password = 'Hod123!'
                else:
                    password = 'Teacher123!'

            if not password:
                messages.error(request, 'Please provide a password for the new user.')
                validation_error = True

            if not validation_error:
                try:
                    new_user = User.objects.create_user(
                        username=username,
                        password=password,
                        first_name=first_name,
                        last_name=last_name,
                        email=email,
                        role=role,
                        department=department if role in ['teacher', 'accounts_clerk', 'hod_academics', 'hod_sports', 'hod_counselling'] else '',
                        teacher_subjects=teacher_subjects if role == 'teacher' else '',
                        is_class_teacher=(request.POST.get('is_class_teacher') == 'on') if role == 'teacher' else False,
                        class_teacher_of=(class_teacher_of if role == 'teacher' else ''),
                        class_teacher_stream=(class_teacher_stream if role == 'teacher' else ''),
                        class_name=student_fields['class_name'] if role == 'student' else '',
                        admission_number=(student_fields['admission_number'] if role == 'student' and student_fields['admission_number'] else None),
                        birth_certificate_number=(student_fields['birth_certificate_number'] if role == 'student' and student_fields['birth_certificate_number'] else None),
                        gender=student_fields['gender'] if role == 'student' else '',
                        pathway=student_fields['pathway'] if role == 'student' else '',
                        parent_name=student_fields['parent_name'] if role == 'student' else '',
                        parent_id_number=student_fields['parent_id_number'] if role == 'student' else '',
                        parent_phone=student_fields['parent_phone'] if role == 'student' else '',
                        parent_email=student_fields['parent_email'] if role == 'student' else '',
                        parent_address=student_fields['parent_address'] if role == 'student' else '',
                        transport_mode=student_fields['transport_mode'] if role == 'student' else '',
                        transport_route=student_fields['transport_route'] if role == 'student' else '',
                        transport_pickup_point=student_fields['transport_pickup_point'] if role == 'student' else '',
                        transport_contact_name=student_fields['transport_contact_name'] if role == 'student' else '',
                        transport_contact_phone=student_fields['transport_contact_phone'] if role == 'student' else '',
                        school=(current_school if request.user.role == 'school_admin' else None),
                    )

                    if role == 'student' and student_fields['date_of_birth']:
                        new_user.date_of_birth = student_fields['date_of_birth']
                        new_user.save()

                    if role == 'student':
                        StudentBalance.objects.create(student=new_user)

                        # Notify class teacher(s) when a student is admitted
                        if student_fields['class_name']:
                            class_teachers = User.objects.filter(
                                role='teacher',
                                is_class_teacher=True,
                                class_teacher_of=student_fields['class_name']
                            )
                            for teacher in class_teachers:
                                note = Notification.objects.create(
                                    message=f'New student admitted to {student_fields["class_name"]}: {new_user.get_full_name()} ({new_user.admission_number}).',
                                    created_by=new_user
                                )
                                note.recipients.add(teacher)

                    try:
                        note = Notification.objects.create(
                            message=f'New {role.title()} {new_user.get_full_name()} registered by {request.user.get_full_name()}',
                            created_by=request.user
                        )
                        note.recipients.add(request.user)
                        admins = User.objects.filter(role__in=['site_admin', 'school_admin'])
                        note.recipients.add(*admins)
                    except Exception:
                        pass

                    success_message = f'{role.replace("_", " ").title()} {new_user.get_full_name()} registered successfully.'
                    if not password_provided:
                        success_message += f' Default password: {password}'
                    messages.success(request, success_message)
                    return redirect('user_management')
                except IntegrityError:
                    messages.error(request, 'Error creating user: a user with that admission number already exists.')
                except Exception as e:
                    messages.error(request, f'Error creating user: {str(e)}')

    context = {
        'classes': classes,
        'departments': departments,
        'streams': streams,
        'pathways': SchoolPathway.objects.filter(school=current_school).order_by('name') if current_school else SchoolPathway.objects.none(),
        'selected_role': selected_role,
        'mode': mode,
    }
    return render(request, 'school/register_student.html', context)

@login_required
def bulk_upload_invalid_rows_report(request):
    if request.user.role not in ['site_admin', 'school_admin'] and not request.user.is_superuser:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    skipped_rows = request.session.pop('bulk_skipped_rows', None)
    if not skipped_rows:
        messages.info(request, 'There are no invalid bulk upload rows to review.')
        return redirect('register_user_select')

    return render(request, 'school/bulk_invalid_rows_report.html', {
        'skipped_rows': skipped_rows,
    })

@login_required
def registration_requirements(request):
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    return render(request, 'school/registration_requirements.html', {
        'section': 'requirements'
    })

@login_required
def system_settings(request):
    """Simple admin system settings page for school branding and site defaults."""
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    school_settings = get_school_settings(request)
    if request.method == 'POST':
        if request.user.role == 'school_admin':
            if not current_school:
                messages.error(request, 'Unable to determine your school context. Contact admin.')
                return redirect('dashboard')

            current_school.name = request.POST.get('school_name', current_school.name).strip()
            current_school.sms_sender_name = request.POST.get('sms_sender_name', current_school.sms_sender_name).strip() or current_school.sms_sender_name
            current_school.sms_school_name = request.POST.get('sms_school_name', current_school.sms_school_name).strip() or current_school.sms_school_name
            current_school.sms_result_note = request.POST.get('sms_result_note', current_school.sms_result_note).strip() or current_school.sms_result_note
            current_school.sms_reply_notice = request.POST.get('sms_reply_notice', current_school.sms_reply_notice).strip() or current_school.sms_reply_notice
            current_school.address = request.POST.get('school_address', current_school.address).strip()
            current_school.phone = request.POST.get('school_phone', current_school.phone).strip()
            current_school.email = request.POST.get('school_email', current_school.email).strip()
            current_school.website = request.POST.get('school_website', current_school.website).strip()

            if 'logo_upload' in request.FILES:
                logo_file = request.FILES['logo_upload']
                if logo_file:
                    if logo_file.size > 5 * 1024 * 1024:
                        messages.error(request, 'Logo file is too large. Maximum size is 5MB.')
                        return render(request, 'school/system_settings.html', {'school_settings': school_settings})

                    valid_extensions = ['jpg', 'jpeg', 'png', 'gif']
                    file_ext = logo_file.name.split('.')[-1].lower()
                    if file_ext not in valid_extensions:
                        messages.error(request, 'Invalid file type. Allowed: JPG, PNG, GIF.')
                        return render(request, 'school/system_settings.html', {'school_settings': school_settings})

                    current_school.logo = logo_file
                    current_school.logo_url = ''
            else:
                logo_url = request.POST.get('school_logo_url', '').strip()
                if logo_url:
                    current_school.logo_url = logo_url

            current_school.save()

            # Also update SchoolSettings for school_admin
            school_settings.tagline = request.POST.get('tagline', school_settings.tagline).strip()
            school_settings.current_term = request.POST.get('current_term', school_settings.current_term).strip() or school_settings.current_term
            school_settings.academic_year = request.POST.get('academic_year', school_settings.academic_year).strip()
            school_settings.school_address = request.POST.get('school_address', school_settings.school_address).strip()
            school_settings.school_phone = request.POST.get('school_phone', school_settings.school_phone).strip()
            school_settings.school_email = request.POST.get('school_email', school_settings.school_email).strip()
            school_settings.school_website = request.POST.get('school_website', school_settings.school_website).strip()
            school_settings.login_page_headline = request.POST.get('login_page_headline', school_settings.login_page_headline).strip()
            school_settings.login_page_subtitle = request.POST.get('login_page_subtitle', school_settings.login_page_subtitle).strip()
            school_settings.login_display_order = request.POST.get('login_display_order', school_settings.login_display_order)
            
            # Handle logo upload for SchoolSettings
            if 'logo_upload' in request.FILES:
                logo_file = request.FILES['logo_upload']
                if logo_file:
                    from django.core.files.storage import default_storage
                    from django.utils import timezone as dj_timezone
                    import os

                    timestamp = int(dj_timezone.now().timestamp())
                    file_ext = logo_file.name.split('.')[-1].lower()
                    safe_name = f'school_settings_logo_{timestamp}.{file_ext}'
                    try:
                        logo_file.seek(0)
                    except Exception:
                        pass

                    saved_path = default_storage.save(os.path.join('school_logos', safe_name), logo_file)
                    try:
                        media_url = default_storage.url(saved_path)
                    except Exception:
                        media_url = f'/media/{saved_path.lstrip("/")}'
                    school_settings.school_logo_url = media_url
            else:
                logo_url = request.POST.get('school_logo_url', '').strip()
                if logo_url:
                    school_settings.school_logo_url = logo_url

            school_settings.save()
            messages.success(request, 'School branding has been updated.')
            return redirect('system_settings')

        school_settings.school_name = request.POST.get('school_name', school_settings.school_name).strip()
        school_settings.tagline = request.POST.get('tagline', school_settings.tagline).strip()
        # Only allow site admins to change the global footer text
        if request.user.role == 'site_admin':
            school_settings.footer_text = request.POST.get('footer_text', school_settings.footer_text).strip()
        else:
            # ignore any attempted changes by non-site-admins
            pass

        if current_school:
            current_school.sms_sender_name = request.POST.get('sms_sender_name', current_school.sms_sender_name).strip() or current_school.sms_sender_name
            current_school.sms_school_name = request.POST.get('sms_school_name', current_school.sms_school_name).strip() or current_school.sms_school_name
            current_school.sms_result_note = request.POST.get('sms_result_note', current_school.sms_result_note).strip() or current_school.sms_result_note
            current_school.sms_reply_notice = request.POST.get('sms_reply_notice', current_school.sms_reply_notice).strip() or current_school.sms_reply_notice
            current_school.save(update_fields=['sms_sender_name', 'sms_school_name', 'sms_result_note', 'sms_reply_notice'])
        school_settings.notification_expiry_days = int(request.POST.get('notification_expiry_days', school_settings.notification_expiry_days) or school_settings.notification_expiry_days)
        school_settings.school_address = request.POST.get('school_address', school_settings.school_address).strip()
        school_settings.school_phone = request.POST.get('school_phone', school_settings.school_phone).strip()
        school_settings.school_email = request.POST.get('school_email', school_settings.school_email).strip()
        school_settings.school_website = request.POST.get('school_website', school_settings.school_website).strip()
        school_settings.login_page_headline = request.POST.get('login_page_headline', school_settings.login_page_headline).strip()
        school_settings.login_page_subtitle = request.POST.get('login_page_subtitle', school_settings.login_page_subtitle).strip()
        school_settings.login_display_order = request.POST.get('login_display_order', school_settings.login_display_order)
        school_settings.current_term = request.POST.get('current_term', school_settings.current_term).strip() or school_settings.current_term
        school_settings.academic_year = request.POST.get('academic_year', school_settings.academic_year).strip()
        
        # Handle logo upload
        if 'logo_upload' in request.FILES:
            logo_file = request.FILES['logo_upload']
            if logo_file:
                # Validate file size (5MB max)
                if logo_file.size > 5 * 1024 * 1024:
                    messages.error(request, 'Logo file is too large. Maximum size is 5MB.')
                    return render(request, 'school/system_settings.html', {'school_settings': school_settings})
                
                # Validate file type
                valid_extensions = ['jpg', 'jpeg', 'png', 'gif']
                file_ext = logo_file.name.split('.')[-1].lower()
                if file_ext not in valid_extensions:
                    messages.error(request, 'Invalid file type. Allowed: JPG, PNG, GIF.')
                    return render(request, 'school/system_settings.html', {'school_settings': school_settings})
                
                # Save file using Django storage to ensure proper handling and unique name
                from django.core.files.storage import default_storage
                from django.utils import timezone as dj_timezone
                import os

                timestamp = int(dj_timezone.now().timestamp())
                safe_name = f'school_settings_logo_{timestamp}.{file_ext}'
                # Ensure uploaded file pointer is at start
                try:
                    logo_file.seek(0)
                except Exception:
                    pass

                saved_path = default_storage.save(os.path.join('school_logos', safe_name), logo_file)
                try:
                    media_url = default_storage.url(saved_path)
                except Exception:
                    media_url = f'/media/{saved_path.lstrip("/")}'
                school_settings.school_logo_url = media_url
        else:
            # If no file uploaded, check if URL was provided
            logo_url = request.POST.get('school_logo_url', '').strip()
            if logo_url:
                school_settings.school_logo_url = logo_url
        
        school_settings.save()
        messages.success(request, 'School branding and system settings have been updated.')
        return redirect('system_settings')

    if request.user.role == 'school_admin' and current_school:
        school_settings.school_name = current_school.name
        school_settings.school_address = current_school.address
        school_settings.school_phone = current_school.phone
        school_settings.school_email = current_school.email
        school_settings.school_website = current_school.website
        if getattr(current_school, 'logo', None):
            school_settings.school_logo_url = current_school.logo.url
        elif getattr(current_school, 'logo_url', None):
            school_settings.school_logo_url = current_school.logo_url

    return render(request, 'school/system_settings.html', {
        'school_settings': school_settings,
        'school_name': school_settings.school_name,
    })


@login_required
def admin_panel(request):
    if request.user.role != 'site_admin':
        messages.error(request, 'Access denied. Site admin privileges required.')
        return redirect('dashboard')

    school_status = request.GET.get('school_status', 'all')
    school_search = request.GET.get('school_search', '').strip()
    code_status = request.GET.get('code_status', 'all')
    package_filter = request.GET.get('package', '')

    packages = Package.objects.order_by('name')
    schools = School.objects.all()
    activation_codes = ActivationCode.objects.select_related('package', 'issued_by', 'used_by').order_by('-created_at')

    if school_status == 'active':
        schools = schools.filter(is_active=True)
    elif school_status == 'inactive':
        schools = schools.filter(is_active=False)

    if school_search:
        schools = schools.filter(Q(name__icontains=school_search) | Q(email__icontains=school_search) | Q(phone__icontains=school_search))

    if code_status == 'used':
        activation_codes = activation_codes.filter(used=True)
    elif code_status == 'unused':
        activation_codes = activation_codes.filter(used=False)

    if package_filter.isdigit():
        activation_codes = activation_codes.filter(package_id=int(package_filter))

    summary = {
        'total_schools': School.objects.count(),
        'active_schools': School.objects.filter(is_active=True).count(),
        'inactive_schools': School.objects.filter(is_active=False).count(),
        'total_codes': ActivationCode.objects.count(),
        'used_codes': ActivationCode.objects.filter(used=True).count(),
        'unused_codes': ActivationCode.objects.filter(used=False).count(),
    }

    school_settings = SchoolSettings.get_current()
    expiry_days = max(school_settings.notification_expiry_days or 30, 0)
    now = timezone.now()
    notification_qs = Notification.objects.all().select_related('created_by').prefetch_related('recipients').order_by('-created_at')
    if expiry_days > 0:
        notification_qs = notification_qs.filter(created_at__gte=now - timedelta(days=expiry_days))

    recent_notification_rows = []
    for note in notification_qs:
        for recipient in note.recipients.all():
            school_name = None
            if recipient.school:
                school_name = recipient.school.name
            elif note.created_by and getattr(note.created_by, 'school', None):
                school_name = note.created_by.school.name
            else:
                school_name = 'Platform'

            recent_notification_rows.append({
                'school': school_name,
                'receiver': recipient.get_full_name() or recipient.username,
                'time': note.created_at,
                'message': note.message,
            })
            if len(recent_notification_rows) >= 10:
                break
        if len(recent_notification_rows) >= 10:
            break

    activity_by_school = School.objects.annotate(
        activity_count=Count('users__notifications', distinct=True)
    ).order_by('-activity_count')[:5]

    recent_activity_count = Notification.objects.filter(created_at__gte=now - timedelta(days=7)).count()
    schools_with_recent_activity = School.objects.filter(users__notifications__created_at__gte=now - timedelta(days=7)).distinct().count()

    package_breakdown = packages.annotate(
        total_codes=Count('activation_codes'),
        active_schools=Count('activation_codes__used_by', distinct=True)
    )

    return render(request, 'school/admin_panel.html', {
        'packages': packages,
        'package_breakdown': package_breakdown,
        'recent_codes': activation_codes[:20],
        'schools': schools[:20],
        'summary': summary,
        'filters': {
            'school_status': school_status,
            'school_search': school_search,
            'code_status': code_status,
            'package_filter': package_filter,
        },
        'school_settings': school_settings,
        'recent_notifications': recent_notification_rows,
        'activity_by_school': activity_by_school,
        'total_notifications': Notification.objects.count(),
        'recent_activity_count': recent_activity_count,
        'schools_with_recent_activity': schools_with_recent_activity,
        'expiry_days': expiry_days,
    })


@login_required
def admin_notifications(request):
    if request.user.role != 'site_admin':
        messages.error(request, 'Access denied. Site admin privileges required.')
        return redirect('dashboard')

    school_settings = SchoolSettings.get_current()
    expiry_days = max(school_settings.notification_expiry_days or 30, 0)
    now = timezone.now()
    notifications = Notification.objects.all().select_related('created_by').prefetch_related('recipients').order_by('-created_at')
    if expiry_days > 0:
        notifications = notifications.filter(created_at__gte=now - timedelta(days=expiry_days))

    notification_rows = []
    for note in notifications:
        for recipient in note.recipients.all():
            school_name = None
            if recipient.school:
                school_name = recipient.school.name
            elif note.created_by and getattr(note.created_by, 'school', None):
                school_name = note.created_by.school.name
            else:
                school_name = 'Platform'

            notification_rows.append({
                'school': school_name,
                'subject': getattr(note, 'subject', note.message),
                'receiver': recipient.get_full_name() or recipient.username,
                'time': note.created_at,
            })

    return render(request, 'school/admin_notifications.html', {
        'recent_notifications': notification_rows,
        'expiry_days': expiry_days,
    })


@require_POST
@login_required
def export_schools_csv(request):
    if request.user.role != 'site_admin':
        messages.error(request, 'Access denied. Site admin privileges required.')
        return redirect('dashboard')

    schools = School.objects.order_by('name')
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="schools_export.csv"'

    writer = csv.writer(response)
    writer.writerow(['Name', 'Email', 'Phone', 'Address', 'Website', 'Active', 'Created At'])
    for school in schools:
        writer.writerow([school.name, school.email, school.phone, school.address, school.website, 'Yes' if school.is_active else 'No', school.created_at])

    return response


@require_POST
@login_required
def export_activation_codes_csv(request):
    if request.user.role != 'site_admin':
        messages.error(request, 'Access denied. Site admin privileges required.')
        return redirect('dashboard')

    codes = ActivationCode.objects.select_related('package', 'used_by').order_by('-created_at')
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="activation_codes_export.csv"'

    writer = csv.writer(response)
    writer.writerow(['Code', 'Package', 'Used', 'Used By', 'Used At', 'Issued By', 'Created At'])
    for code in codes:
        writer.writerow([
            code.code,
            code.package.name,
            'Yes' if code.used else 'No',
            code.used_by.name if code.used_by else '',
            code.used_at,
            code.issued_by.get_full_name() if code.issued_by else '',
            code.created_at,
        ])

    return response


@require_POST
@login_required
def issue_activation_code(request):
    if not is_super_admin(request.user):
        messages.error(request, 'Access denied. Superadmin privileges required.')
        return redirect('dashboard')

    package_id = request.POST.get('package_id')
    if not package_id or not package_id.isdigit():
        messages.error(request, 'Please select a valid package to issue an activation code.')
        return redirect('admin_panel_school_list')

    try:
        pkg = Package.objects.get(id=int(package_id))
    except Package.DoesNotExist:
        messages.error(request, 'Package not found.')
        return redirect('admin_panel_school_list')

    code = ActivationCode.objects.create(package=pkg, issued_by=request.user)
    messages.success(request, f'Activation code issued: {code.code}')
    return redirect('superadmin_activation_codes')


def activate_school(request):
    # public endpoint to consume an activation code and activate or register a school
    inactive_schools = []
    if request.user.is_authenticated and is_super_admin(request.user):
        qs = School.objects.filter(
            Q(is_active=False) |
            (Q(subscriptions__active=True) & Q(subscriptions__end_date__lt=timezone.now()))
        ).distinct().order_by('name')
        # Convert to lightweight list with 'has_admin' flag for template JS
        inactive_schools = []
        for s in qs:
            try:
                has_admin = User.objects.filter(school=s, role='school_admin').exists()
            except Exception:
                has_admin = False
            inactive_schools.append({'id': s.id, 'name': s.name, 'has_admin': has_admin})

    if request.method == 'POST':
        code_value = request.POST.get('code', '').strip()
        school_id = request.POST.get('school_id')
        school_name = request.POST.get('school_name', '').strip()
        # We only accept activation code, optional existing school_id, new school_name, and admin_password
        logo_url = None
        admin_password = request.POST.get('admin_password', '').strip()

        if not code_value:
            messages.error(request, 'Activation code is required.')
            return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})


        try:
            code = ActivationCode.objects.get(code__iexact=code_value)
        except ActivationCode.DoesNotExist:
            messages.error(request, 'Invalid activation code.')
            return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})

        if code.used:
            messages.error(request, 'This activation code has already been used.')
            return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})

        school = None
        if school_id and school_id.isdigit():
            school = School.objects.filter(id=int(school_id)).first()
            if not school:
                messages.error(request, 'Selected school was not found.')
                return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})
        elif school_name:
            # Treat the submitted school name as a request to register a new school
            # rather than resolving an existing school by name. This allows multiple
            # distinct schools to exist even when they share the same display name.
            school = None

        if school:
            was_active = school.is_active
            was_expired = school.is_package_expired()
            if school.is_active and not was_expired:
                messages.error(request, 'The selected school is already active.')
                return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})
            # If the school already has subscriptions, ensure the activation code
            # matches the package previously associated with the school. Do not
            # allow using a code for package A to activate a school registered
            # to use package B.
            latest_sub = school.subscriptions.order_by('-created_at').first()
            if latest_sub and latest_sub.package_id != code.package_id:
                messages.error(request, 'Activation code package does not match the school\'s package.')
                return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})
            school.is_active = True
            school.save()
            school.users.filter(is_active=False).update(is_active=True)
            if was_active and was_expired:
                action_text = 'reactivated'
            else:
                action_text = 'activated'
        else:
            if not school_name:
                messages.error(request, 'Provide a username for the school admin or choose an existing inactive school.')
                return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})
            school = School.objects.create(name=school_name, is_active=True)
            action_text = 'registered and activated'

        # Use the submitted username as the admin login name when creating a new school
        # account. This keeps the username/password login flow simple and matches the
        # form's intended workflow.
        if school_name and not school_id:
            base_username = slugify(school_name) or school_name.strip().lower().replace(' ', '_')
            username = base_username
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f"{base_username}_{counter}"
                counter += 1
        else:
            base_username = slugify(school.name) or school.name.lower().replace(' ', '_')
            username = base_username
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f"{base_username}_{counter}"
                counter += 1

        # Reuse an existing school admin when reactivating so credentials are retained.
        # Only create a new admin user if none exists for this school.
        admin_user = None
        try:
            existing_admin = User.objects.filter(school=school, role='school_admin').order_by('-date_joined').first()
        except Exception:
            existing_admin = None

        if existing_admin:
            admin_user = existing_admin
            username = admin_user.username
        else:
            # Creating a new admin requires a password
            if not admin_password:
                messages.error(request, 'Admin password is required when creating a new admin account.')
                return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})

            try:
                # ensure username uniqueness
                counter = 1
                base_username = username
                while User.objects.filter(username=username).exists():
                    username = f"{base_username}_{counter}"
                    counter += 1

                admin_user = User.objects.create_user(
                    username=username,
                    password=admin_password,
                    role='school_admin',
                    is_active=True,
                )
                try:
                    admin_user.school = school
                    admin_user.save()
                except Exception:
                    pass
            except Exception as e:
                print(f"✗ Failed to create admin account: {str(e)}")
                import traceback
                traceback.print_exc()
                messages.error(request, f'Failed to create admin account: {str(e)}')
                return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})

        start = timezone.now()
        end = start + timezone.timedelta(days=code.package.duration_days)
        sub = Subscription.objects.create(
            school=school,
            package=code.package,
            price=code.package.price,
            start_date=start,
            end_date=end,
            active=True,
            activated_by=request.user if request.user.is_authenticated else None,
        )
        code.mark_used(school)

        # Ensure the created admin user is linked to a site_admin School record if that app exists.
        # This provides the `managed_school` relation used by login and access checks.
        try:
            if SiteAdminSchool is not None:
                # Create a separate site_admin mirror for each main school registration.
                # Using the school name as a lookup can collapse distinct schools into one.
                base_slug = (slugify(school.name) or 'school')[:80]
                base_subdomain = base_slug or 'school'
                subdomain = base_subdomain
                counter = 1
                while SiteAdminSchool.objects.filter(subdomain=subdomain).exists():
                    subdomain = f"{base_subdomain}-{counter}"
                    counter += 1

                base_email_local = f"{base_slug or 'school'}-{school.id}"
                email = school.email or f"{base_email_local}@example.invalid"
                email_counter = 1
                while SiteAdminSchool.objects.filter(email=email).exists():
                    email = f"{base_email_local}-{email_counter}@example.invalid"
                    email_counter += 1

                s_as = SiteAdminSchool.objects.create(
                    name=school.name,
                    email=email,
                    phone=school.phone or '',
                    address=school.address or '',
                    city='',
                    state='',
                    country='Kenya',
                    subdomain=subdomain,
                    school_admin=admin_user,
                )
        except Exception:
            # Don't block activation if site_admin linking fails; just continue
            pass

        login_url = f"{request.build_absolute_uri('/')}?school_id={school.id}&u={username}"
        return render(request, 'school/activate_success.html', {
            'school': school,
            'subscription': sub,
            'code': code,
            'admin_username': username,
            'login_url': login_url,
            'login_school': school,
        })

    return render(request, 'school/activate_form.html', {'inactive_schools': inactive_schools})


@login_required
def manage_school_structure(request):
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')

    current_school = get_current_school(request)
    if request.user.role == 'school_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('dashboard')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'save_theme':
            if current_school:
                school_settings = get_school_settings(request)
                if request.POST.get('reset_theme'):
                    selected_theme = 'heritage'
                    primary_color = '#244A86'
                    accent_color = '#D6A928'
                else:
                    selected_theme = request.POST.get('school_theme', 'heritage')
                    primary_color = request.POST.get('primary_color', '').strip().upper()
                    accent_color = request.POST.get('accent_color', '').strip().upper()
                hex_color = re.compile(r'^#[0-9A-F]{6}$')
                if selected_theme in {'heritage', 'garden'} and hex_color.fullmatch(primary_color) and hex_color.fullmatch(accent_color):
                    school_settings.theme = selected_theme
                    school_settings.primary_color = primary_color
                    school_settings.accent_color = accent_color
                    school_settings.save(update_fields=['theme', 'primary_color', 'accent_color', 'updated_at'])
                    messages.success(request, 'Your school colours have been updated.')
                else:
                    messages.error(request, 'Choose valid colours before applying the school theme.')
            else:
                messages.error(request, 'A school context is required to save a theme.')
        elif action == 'add_department':
            name = request.POST.get('department_name', '').strip()
            if not name:
                messages.error(request, 'Enter a department name before submitting.')
            else:
                Department.objects.get_or_create(name__iexact=name, school=current_school, defaults={'name': name, 'school': current_school})
                messages.success(request, f'Department "{name}" registered successfully.')
        elif action == 'add_pathway':
            name = request.POST.get('pathway_name', '').strip()
            if not name:
                messages.error(request, 'Enter a pathway name before submitting.')
            else:
                SchoolPathway.objects.get_or_create(name__iexact=name, school=current_school, defaults={'name': name, 'school': current_school})
                messages.success(request, f'Pathway "{name}" registered successfully.')
        elif action == 'add_subject':
            name = request.POST.get('subject_name', '').strip()
            if not name:
                messages.error(request, 'Enter a subject name before submitting.')
            elif Subject.objects.filter(name__iexact=name).exists():
                messages.warning(request, f'Subject "{name}" is already registered.')
            else:
                Subject.objects.create(name=name)
                messages.success(request, f'Subject "{name}" registered successfully.')
        elif action == 'delete_subject':
            subject_id = request.POST.get('subject_id')
            subject = Subject.objects.filter(id=subject_id).first()
            if subject:
                subject_name = subject.name
                subject.delete()
                messages.success(request, f'Subject "{subject_name}" deleted successfully.')
            else:
                messages.error(request, 'Subject not found.')
        elif action == 'add_class':
            class_name = request.POST.get('class_name', '').strip()
            stream_name = request.POST.get('stream_name', '').strip()
            if not class_name:
                messages.error(request, 'Enter a class name before submitting.')
            else:
                school_class, _ = SchoolClass.objects.get_or_create(name__iexact=class_name, school=current_school, defaults={'name': class_name, 'school': current_school})
                if stream_name:
                    Stream.objects.get_or_create(name__iexact=stream_name, school_class=school_class, defaults={'name': stream_name})
                    messages.success(request, f'Class "{class_name}" and stream "{stream_name}" registered successfully.')
                else:
                    messages.success(request, f'Class "{class_name}" registered successfully.')
        elif action == 'delete_department':
            department_id = request.POST.get('department_id')
            if department_id:
                Department.objects.filter(id=department_id).delete()
                messages.success(request, 'Department deleted successfully.')
        elif action == 'delete_class':
            class_id = request.POST.get('class_id')
            if class_id:
                SchoolClass.objects.filter(id=class_id).delete()
                messages.success(request, 'Class deleted successfully.')
        elif action == 'delete_stream':
            stream_id = request.POST.get('stream_id')
            if stream_id:
                Stream.objects.filter(id=stream_id).delete()
                messages.success(request, 'Stream deleted successfully.')
        return redirect('manage_school_structure')

    if current_school:
        departments = Department.objects.filter(school=current_school).order_by('name')
        streams = Stream.objects.select_related('school_class').filter(school_class__school=current_school).order_by('name')
        school_classes = SchoolClass.objects.select_related('department').filter(school=current_school).order_by('name')
        pathways = SchoolPathway.objects.filter(school=current_school)
        subjects = Subject.objects.order_by('name')
    else:
        departments = Department.objects.order_by('name')
        streams = Stream.objects.select_related('school_class').order_by('name')
        school_classes = SchoolClass.objects.select_related('department').order_by('name')
        pathways = SchoolPathway.objects.all()
        subjects = Subject.objects.order_by('name')

    default_class_names = [
        'PP1', 'PP2',
        'Grade 1', 'Grade 2', 'Grade 3', 'Grade 4', 'Grade 5',
        'Grade 6', 'Grade 7', 'Grade 8', 'Grade 9', 'Grade 10',
        'Grade 11', 'Grade 12',
    ]
    return render(request, 'school/manage_school_structure.html', {
        'departments': departments,
        'streams': streams,
        'school_classes': school_classes,
        'pathways': pathways,
        'subjects': subjects,
        'default_class_names': default_class_names,
        'school_settings': get_school_settings(request),
    })


@login_required
def delete_user_confirm(request, user_id):
    """Confirmation page before deleting a user"""
    # Check if user is site_admin or school_admin
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')
    
    current_school = get_current_school(request)
    # Get the user to delete
    user_to_delete = get_object_or_404(User, id=user_id)
    if request.user.role == 'school_admin':
        if not current_school or user_to_delete.school_id != current_school.id:
            messages.error(request, 'Access denied.')
            return redirect('dashboard')
    
    # Cannot delete yourself or a superuser
    if user_to_delete.id == request.user.id:
        messages.error(request, 'Cannot delete your own account.')
        return redirect('user_management')
    
    if user_to_delete.is_superuser:
        messages.error(request, 'Cannot delete superuser accounts.')
        return redirect('user_management')

    # Protected roles must never be deleted in this flow because they carry
    # essential school administration or operational responsibilities.
    if user_to_delete.role in ['site_admin', 'school_admin', 'accounts_clerk', 'hod_academics', 'hod_sports', 'hod_counselling']:
        messages.error(request, 'This account type cannot be deleted because it is protected and its data must be preserved.')
        return redirect('user_management')

    if request.method == 'POST':
        full_name = user_to_delete.get_full_name()
        confirm_name_1 = request.POST.get('confirm_name_1', '').strip()
        confirm_name_2 = request.POST.get('confirm_name_2', '').strip()
        confirm_name_3 = request.POST.get('confirm_name_3', '').strip()

        if not (confirm_name_1 and confirm_name_2 and confirm_name_3):
            messages.error(request, 'All three confirmation fields are required.')
        elif not (confirm_name_1 == full_name and confirm_name_2 == full_name and confirm_name_3 == full_name):
            messages.error(request, 'Confirmation names did not match the user full name exactly.')
        else:
            deleted_info = f"{user_to_delete.get_full_name()} ({user_to_delete.username}) - Role: {user_to_delete.get_role_display()}"
            try:
                # Keep teacher-submitted assessment data intact; only remove the
                # teacher account itself and the associated student-facing records.
                if user_to_delete.role != 'teacher':
                    purge_user_related_data(user_to_delete)
                user_to_delete.delete()
                messages.success(request, f'User {deleted_info} has been permanently deleted.')
                return redirect('user_management')
            except DatabaseError as e:
                messages.error(request, f'Could not delete user at this time. Database inconsistency: {e}')

    context = {
        'user_to_delete': user_to_delete,
    }
    return render(request, 'school/delete_user_confirm.html', context)


@require_POST
@login_required
def suspend_user(request, user_id):
    """Suspend a user account"""
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')
    
    current_school = get_current_school(request)
    user_to_suspend = get_object_or_404(User, id=user_id)
    if request.user.role == 'school_admin':
        if not current_school or user_to_suspend.school_id != current_school.id:
            messages.error(request, 'Access denied.')
            return redirect('dashboard')
    
    if user_to_suspend.id == request.user.id:
        messages.error(request, 'Cannot suspend your own account.')
        return redirect('user_management')
    
    if user_to_suspend.is_superuser:
        messages.error(request, 'Cannot suspend superuser accounts.')
        return redirect('user_management')
    
    if user_to_suspend.is_active:
        user_to_suspend.is_active = False
        user_to_suspend.save()
        messages.success(request, f'User {user_to_suspend.get_full_name()} has been suspended.')
    else:
        messages.warning(request, 'User is already suspended.')
    
    return redirect('user_management')


@require_POST
@login_required
def unsuspend_user(request, user_id):
    """Activate a suspended user account"""
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('dashboard')
    
    current_school = get_current_school(request)
    user_to_activate = get_object_or_404(User, id=user_id)
    if request.user.role == 'school_admin':
        if not current_school or user_to_activate.school_id != current_school.id:
            messages.error(request, 'Access denied.')
            return redirect('dashboard')
    
    if user_to_activate.is_superuser:
        messages.error(request, 'Cannot modify superuser accounts.')
        return redirect('user_management')
    
    if not user_to_activate.is_active:
        user_to_activate.is_active = True
        user_to_activate.save()
        messages.success(request, f'User {user_to_activate.get_full_name()} has been activated.')
    else:
        messages.warning(request, 'User is already active.')
    
    return redirect('user_management')

@login_required
def fee_management(request):
    """Dashboard showing all finance data for admins"""
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    current_school = get_current_school(request)
    if request.user.role == 'school_admin':
        all_student_balances = StudentBalance.objects.filter(student__school=current_school) if current_school else StudentBalance.objects.none()
        total_paid = Payment.objects.filter(student__school=current_school).aggregate(Sum('amount'))['amount__sum'] or 0
        total_expenses = Expense.objects.filter(recorded_by__school=current_school).aggregate(Sum('amount'))['amount__sum'] or 0
        total_sales = Sale.objects.filter(school=current_school).aggregate(Sum('total_amount'))['total_amount__sum'] or 0
        total_invoices = Invoice.objects.filter(student__school=current_school).aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    else:
        all_student_balances = StudentBalance.objects.all()
        total_paid = Payment.objects.aggregate(Sum('amount'))['amount__sum'] or 0
        total_expenses = Expense.objects.aggregate(Sum('amount'))['amount__sum'] or 0
        total_sales = Sale.objects.aggregate(Sum('total_amount'))['total_amount__sum'] or 0
        total_invoices = Invoice.objects.aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    school_account_balance = total_paid + total_sales - total_expenses
    
    # Count statistics
    total_students_with_balance = all_student_balances.count()
    overdue_count = all_student_balances.filter(amount_due__gt=0).count()
    paid_in_full = all_student_balances.filter(amount_due__lte=0).count()
    
    # Get recent transactions
    recent_payments = scope_queryset_to_school(request, Payment.objects.select_related('student').order_by('-payment_date'), 'student__school')[:15]
    recent_invoices = scope_queryset_to_school(request, Invoice.objects.select_related('student').order_by('-issue_date'), 'student__school')[:15]
    recent_expenses = scope_queryset_to_school(request, Expense.objects.order_by('-expense_date'), 'recorded_by__school')[:15]
    
    # Payment method breakdown
    payment_breakdown = scope_queryset_to_school(request, Payment.objects, 'student__school').values('payment_method').annotate(
        total=Sum('amount'),
        count=Count('id')
    ).order_by('-total')
    
    # Top expense types
    expense_breakdown = scope_queryset_to_school(request, Expense.objects, 'recorded_by__school').values('expense_type').annotate(
        total=Sum('amount'),
        count=Count('id')
    ).order_by('-total')
    
    context = {
        'school_account_balance': school_account_balance,
        'total_paid': total_paid,
        'total_expenses': total_expenses,
        'total_invoices': total_invoices,
        'total_students': total_students_with_balance,
        'overdue_count': overdue_count,
        'paid_in_full': paid_in_full,
        'recent_payments': recent_payments,
        'recent_invoices': recent_invoices,
        'recent_expenses': recent_expenses,
        'payment_breakdown': payment_breakdown,
        'expense_breakdown': expense_breakdown,
    }
    return render(request, 'school/fee_management.html', context)

@login_required
def finance_access_controls(request):
    """Manage finance access controls and permissions for accounts clerks"""
    if request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied')
        return redirect('dashboard')
    
    school_settings = SchoolSettings.get_current()
    
    if request.method == 'POST':
        # Clerk Permissions
        school_settings.clerk_can_send_invoices = request.POST.get('clerk_can_send_invoices') == 'on'
        school_settings.clerk_can_record_payments = request.POST.get('clerk_can_record_payments') == 'on'
        school_settings.clerk_can_record_expenses = request.POST.get('clerk_can_record_expenses') == 'on'
        school_settings.clerk_can_delete_records = request.POST.get('clerk_can_delete_records') == 'on'
        
        # Invoice Controls
        school_settings.require_invoice_approval = request.POST.get('require_invoice_approval') == 'on'
        school_settings.auto_send_reminders = request.POST.get('auto_send_reminders') == 'on'
        school_settings.reminder_days = int(request.POST.get('reminder_days', 7))
        
        # Expense Controls
        school_settings.expense_approval_required = request.POST.get('expense_approval_required') == 'on'
        school_settings.max_expense_amount = request.POST.get('max_expense_amount', 50000)
        
        # Payment Methods
        payment_methods = {
            'mpesa': request.POST.get('payment_mpesa') == 'on',
            'bank_transfer': request.POST.get('payment_bank_transfer') == 'on',
            'cash': request.POST.get('payment_cash') == 'on',
            'cheque': request.POST.get('payment_cheque') == 'on',
        }
        school_settings.payment_methods = json.dumps(payment_methods)
        
        # Receipt Formatting
        school_settings.receipt_title = request.POST.get('receipt_title', school_settings.receipt_title).strip()
        school_settings.receipt_subtitle = request.POST.get('receipt_subtitle', school_settings.receipt_subtitle).strip()
        school_settings.receipt_footer_text = request.POST.get('receipt_footer_text', school_settings.receipt_footer_text).strip()
        school_settings.receipt_layout_style = request.POST.get('receipt_layout_style', school_settings.receipt_layout_style)
        # Report Formatting
        school_settings.report_layout_style = request.POST.get('report_layout_style', getattr(school_settings, 'report_layout_style', 'modern'))

        # Dashboard Features
        dashboard_features = {
            'financial_summary': request.POST.get('feature_summary') == 'on',
            'payment_history': request.POST.get('feature_payment_history') == 'on',
            'invoice_list': request.POST.get('feature_invoices') == 'on',
            'student_balances': request.POST.get('feature_balances') == 'on',
            'expense_tracking': request.POST.get('feature_expenses') == 'on',
            'reports': request.POST.get('feature_reports') == 'on',
        }
        school_settings.clerk_dashboard_features = json.dumps(dashboard_features)
        
        school_settings.payment_receipts_enabled = request.POST.get('payment_receipts_enabled') == 'on'
        school_settings.save()
        messages.success(request, 'Finance access controls have been updated successfully.')
        return redirect('finance_access_controls')
    
    # Parse JSON fields for template
    try:
        payment_methods = json.loads(school_settings.payment_methods)
    except:
        payment_methods = {'mpesa': True, 'bank_transfer': True, 'cash': True, 'cheque': True}
    
    try:
        dashboard_features = json.loads(school_settings.clerk_dashboard_features)
    except:
        dashboard_features = {'financial_summary': True, 'payment_history': True, 'invoice_list': True, 'student_balances': True, 'expense_tracking': True, 'reports': True}
    
    context = {
        'school_settings': school_settings,
        'payment_methods': payment_methods,
        'dashboard_features': dashboard_features,
        'section': 'finance_access',
    }
    return render(request, 'school/finance_access_controls.html', context)



@login_required
def hod_class_detail(request, class_name):
    """HOD - Detailed class performance view with analytics and export options."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    students = users_for_request(request).filter(role='student', class_name=class_name).order_by('last_name', 'first_name')
    all_marks = StudentMark.objects.filter(student__in=students).select_related('assessment', 'assessment__subject', 'student')
    
    # Calculate class statistics
    class_stats = {
        'total_students': students.count(),
        'total_assessments': all_marks.count(),
        'average_score': round(all_marks.aggregate(avg=Avg('score'))['avg'] or 0, 1),
        'highest_score': all_marks.aggregate(max=Max('score'))['max'] or 0,
        'lowest_score': all_marks.aggregate(min=Min('score'))['min'] or 0,
    }
    
    # Performance by subject
    subject_performance = {}
    for mark in all_marks:
        subject_name = mark.assessment.subject.name
        if subject_name not in subject_performance:
            subject_performance[subject_name] = {'scores': [], 'count': 0}
        subject_performance[subject_name]['scores'].append(mark.score)
        subject_performance[subject_name]['count'] += 1
    
    subject_stats = []
    for subject, data in subject_performance.items():
        if data['scores']:
            subject_stats.append({
                'subject': subject,
                'average': round(sum(data['scores']) / len(data['scores']), 1),
                'count': data['count'],
                'highest': max(data['scores']),
                'lowest': min(data['scores']),
            })
    
    subject_stats.sort(key=lambda x: x['average'], reverse=True)
    
    # Student performance summary
    student_summaries = []
    for student in students:
        student_marks = all_marks.filter(student=student)
        scores = [m.score for m in student_marks if m.score is not None]
        if scores:
            student_summaries.append({
                'student': student,
                'average': round(sum(scores) / len(scores), 1),
                'total_assessments': len(scores),
                'highest': max(scores),
                'lowest': min(scores),
                'rank': 0,
            })
    
    student_summaries.sort(key=lambda x: x['average'], reverse=True)
    for i, summary in enumerate(student_summaries, 1):
        summary['rank'] = i
    
    context = {
        'user': request.user,
        'class_name': class_name,
        'class_stats': class_stats,
        'subject_stats': subject_stats,
        'student_summaries': student_summaries,
        'section': 'hod_careers',
    }
    return render(request, 'school/hod/class_detail.html', context)


@login_required
def hod_student_detail(request, student_id):
    """HOD - Individual student performance history and analytics."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    student = get_object_or_404(users_for_request(request), id=student_id, role='student')
    marks = StudentMark.objects.filter(student=student).select_related('assessment', 'assessment__subject', 'assessment__teacher').order_by('-assessment__submitted_at')
    
    # Calculate student statistics
    scores = [m.score for m in marks if m.score is not None]
    student_stats = {
        'total_assessments': marks.count(),
        'average_score': round(sum(scores) / len(scores), 1) if scores else 0,
        'highest_score': max(scores) if scores else 0,
        'lowest_score': min(scores) if scores else 0,
    }
    
    # Performance by subject
    subject_performance = {}
    for mark in marks:
        subject_name = mark.assessment.subject.name
        if subject_name not in subject_performance:
            subject_performance[subject_name] = {'scores': [], 'assessments': []}
        subject_performance[subject_name]['scores'].append(mark.score)
        subject_performance[subject_name]['assessments'].append(mark)
    
    subject_breakdown = []
    for subject, data in subject_performance.items():
        if data['scores']:
            subject_breakdown.append({
                'subject': subject,
                'average': round(sum(data['scores']) / len(data['scores']), 1),
                'count': len(data['scores']),
                'highest': max(data['scores']),
                'lowest': min(data['scores']),
                'trend': 'improving' if len(data['scores']) >= 2 and data['scores'][-1] > data['scores'][0] else 'stable',
            })
    
    subject_breakdown.sort(key=lambda x: x['average'], reverse=True)
    
    # Recent performance trend (last 10 assessments)
    recent_marks = marks[:10]
    performance_trend = [{'date': m.assessment.submitted_at, 'score': m.score, 'subject': m.assessment.subject.name} for m in recent_marks]
    
    context = {
        'user': request.user,
        'student': student,
        'marks': marks,
        'student_stats': student_stats,
        'subject_breakdown': subject_breakdown,
        'performance_trend': performance_trend,
        'section': 'hod_careers',
    }
    return render(request, 'school/hod/student_detail.html', context)


@login_required
def hod_bulk_send_results(request):
    """HOD - Bulk send multiple assessment results to students."""
    if request.user.role != 'hod_academics' and request.user.role not in ['site_admin', 'school_admin']:
        messages.error(request, 'Access denied.')
        return redirect('dashboard')

    if request.method == 'POST':
        assessment_ids = request.POST.getlist('assessment_ids')
        if not assessment_ids:
            messages.error(request, 'No assessments selected.')
            return redirect('hod_careers')
        
        assessments = Assessment.objects.filter(id__in=assessment_ids, status='submitted', sent_to_students=False)
        
        sent_count = 0
        for assessment in assessments:
            assessment.sent_to_students = True
            assessment.save()
            
            # Send notifications to affected students
            affected_students = assessment.marks.values_list('student_id', flat=True).distinct()
            for student_id in affected_students:
                notification = Notification.objects.create(
                    created_by=request.user,
                    message=f'Your {assessment.subject.name} results ({assessment.assessment_type}) are now available.'
                )
                notification.recipients.add(student_id)
            sent_count += 1
        
        messages.success(request, f'Successfully sent results for {sent_count} assessment(s) to students.')
        return redirect('hod_careers')
    
    # GET request - show available assessments
    submitted_assessments = Assessment.objects.filter(
        status='submitted', 
        sent_to_students=False
    ).select_related('subject', 'teacher').order_by('-submitted_at')
    
    student_classes = users_for_request(request).filter(role='student').values_list('class_name', flat=True).distinct().order_by('class_name')
    subjects = Subject.objects.all().order_by('name')
    teachers = users_for_request(request).filter(role='teacher').order_by('last_name', 'first_name')
    
    context = {
        'user': request.user,
        'submitted_assessments': submitted_assessments,
        'student_classes': student_classes,
        'subjects': subjects,
        'teachers': teachers,
        'section': 'hod_careers',
    }
    return render(request, 'school/hod/bulk_send_results.html', context)
