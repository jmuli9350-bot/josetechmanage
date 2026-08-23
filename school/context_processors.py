from .models import Notification, SchoolSettings, PlatformSettings
from django.db import OperationalError, ProgrammingError
from django.utils import timezone
from datetime import timedelta


def _contrast_text_color(hex_color):
    try:
        red, green, blue = (int(hex_color[index:index + 2], 16) for index in (1, 3, 5))
        channels = []
        for channel in (red, green, blue):
            normalized = channel / 255
            channels.append(normalized / 12.92 if normalized <= 0.04045 else ((normalized + 0.055) / 1.055) ** 2.4)
        luminance = 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        return '#111827' if luminance > 0.42 else '#FFFFFF'
    except (TypeError, ValueError):
        return '#111827'

def user_notifications(request):
    try:
        current_school = getattr(request, 'current_school', None) or (request.user.school if getattr(request.user, 'is_authenticated', False) else None)
        school_settings = SchoolSettings.get_for_school(current_school)
        platform_settings = PlatformSettings.get_current()
        if request.user.is_authenticated:
            expiry_days = max(school_settings.notification_expiry_days or 30, 0)
            notes = Notification.objects.filter(recipients=request.user).order_by('-created_at')
            if expiry_days > 0:
                notes = notes.filter(created_at__gte=timezone.now() - timedelta(days=expiry_days))
            notes = notes[:10]
        else:
            notes = []
    except (OperationalError, ProgrammingError):
        # Database tables don't exist yet (during migrations)
        notes = []
        school_settings = SchoolSettings()
        platform_settings = PlatformSettings()
    
    # Keep platform branding for actual site administrators. A school admin may
    # still reach a legacy /superadmin/ URL from an older navigation link.
    has_user_school = request.user.is_authenticated and getattr(request.user, 'school', None)
    if request.path.startswith('/site-admin/') or (request.path.startswith('/superadmin/') and not has_user_school):
        return {
            'user_notifications': notes,
            'school_settings': school_settings,
            'school_name': 'EduSMART',
            'school_tagline': 'Platform Administration',
            'school_footer_text': 'EduSMART - Platform Administration',
            'school_address': '',
            'school_phone': '',
            'school_email': 'info@josetech.com',
            'school_website': '',
            'school_logo_url': school_settings.school_logo_url,
            'support_whatsapp': platform_settings.support_whatsapp,
            'support_phone': platform_settings.support_phone,
            'support_email': platform_settings.support_email,
            'login_page_headline': school_settings.login_page_headline,
            'login_page_subtitle': school_settings.login_page_subtitle,
            'login_display_order': school_settings.login_display_order,
            'is_site_admin': True,
            'branding_name': 'EduSMART',
            'branding_tagline': 'Platform Administration',
            'school_theme': 'heritage',
            'school_primary_color': '#244A86',
            'school_accent_color': '#D6A928',
            'school_on_primary': '#FFFFFF',
            'school_on_accent': '#111827',
        }
    
    current_school = getattr(request, 'current_school', None) or (request.user.school if getattr(request.user, 'is_authenticated', False) else None)
    
    # Determine branding based on user role
    is_site_admin = request.user.is_authenticated and (request.user.is_superuser or getattr(request.user, 'role', '') == 'site_admin')
    
    if is_site_admin:
        # Site admins see EduSMART branding
        branding_name = 'EduSMART'
        branding_tagline = 'Platform Administration'
        logo_url = school_settings.school_logo_url
    elif current_school:
        branding_name = current_school.name
        branding_tagline = school_settings.tagline
        if getattr(current_school, 'logo', None):
            logo_url = current_school.logo.url
        elif getattr(current_school, 'logo_url', None):
            logo_url = current_school.logo_url
        else:
            # Never inherit another school's logo through shared platform settings.
            logo_url = ''
    else:
        # Regular school users see shared branding if no specific school context
        branding_name = school_settings.school_name
        branding_tagline = school_settings.tagline
        logo_url = school_settings.school_logo_url
    
    return {
        'user_notifications': notes,
        'school_settings': school_settings,
        'school_name': school_settings.school_name,
        'school_tagline': school_settings.tagline,
        'school_footer_text': school_settings.footer_text,
        'school_address': school_settings.school_address,
        'school_phone': school_settings.school_phone,
        'school_email': school_settings.school_email,
        'school_website': school_settings.school_website,
        'school_logo_url': logo_url,
        'school_favicon_url': logo_url,
        'support_whatsapp': platform_settings.support_whatsapp,
        'support_phone': platform_settings.support_phone,
        'support_email': platform_settings.support_email,
        'login_page_headline': school_settings.login_page_headline,
        'login_page_subtitle': school_settings.login_page_subtitle,
        'login_display_order': school_settings.login_display_order,
        # Branding variables that adapt based on user role
        'is_site_admin': is_site_admin,
        'branding_name': branding_name,
        'branding_tagline': branding_tagline,
        'school_theme': school_settings.theme,
        'school_primary_color': school_settings.primary_color,
        'school_accent_color': school_settings.accent_color,
        'school_on_primary': _contrast_text_color(school_settings.primary_color),
        'school_on_accent': _contrast_text_color(school_settings.accent_color),
    }
