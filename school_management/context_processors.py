from school.models import School
from django.db.utils import OperationalError, ProgrammingError

def school_info(request):
    try:
        user_school = request.user.school if getattr(request.user, 'is_authenticated', False) else None

        # Keep platform pages global only when the authenticated user has no school.
        if (request.path.startswith('/site-admin/') or request.path.startswith('/superadmin/')) and not user_school:
            return {
                'school_name': 'EduSMART',
                'school_email': 'info@josetech.com',
                'school_logo_url': None,
            }
        
        # Prefer an explicit current_school set by middleware or the user's school
        school = getattr(request, 'current_school', None) or user_school or School.objects.first()
    except (OperationalError, ProgrammingError):
        # Database table doesn't exist yet (during migrations or initial setup)
        school = None

    # Get school logo URL - prefer uploaded file, fall back to URL field
    logo_url = None
    if school:
        if school.logo:
            logo_url = school.logo.url
        elif school.logo_url:
            logo_url = school.logo_url

    return {
        'school_name': school.name if school else 'EduSMART',
        'school_email': school.email if school else 'info@josetech.com',
        'school_logo_url': logo_url,
    }