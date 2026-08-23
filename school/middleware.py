from django.contrib import messages
from django.contrib.auth import logout
from django.db import DatabaseError
from django.shortcuts import redirect
from django.urls import reverse

from .models import School


class SchoolMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.current_school = None

        # Skip school scoping for superadmin URLs - they run at global level
        if request.path.startswith('/superadmin/'):
            return self.get_response(request)

        if request.user.is_authenticated:
            school = getattr(request.user, 'school', None)
            if not school:
                try:
                    managed_school = getattr(request.user, 'managed_school', None)
                    if managed_school:
                        school = getattr(managed_school, 'school', None)
                        if not school and getattr(managed_school, 'id', None):
                            school = School.objects.filter(id=managed_school.id).first()
                except Exception:
                    school = None
            request.current_school = school

            # Prevent users from manually accessing other schools via school_id parameter
            if school and not request.user.is_superuser and getattr(request.user, 'role', '') != 'site_admin':
                request_school_id = request.GET.get('school_id') or request.POST.get('school_id')
                if request_school_id and str(request_school_id).isdigit():
                    if int(request_school_id) != school.id:
                        logout(request)
                        messages.error(request, 'You are not authorized to access this school.')
                        return redirect_to_login(request)

            if school and not getattr(school, 'is_active', True):
                if getattr(request.user, 'role', '') not in ['site_admin'] and not getattr(request.user, 'is_superuser', False):
                    logout(request)
                    messages.error(request, 'This school account has been suspended. Please contact the site administrator.')
                    return redirect_to_login(request)
        else:
            school_id = request.GET.get('school_id') or request.POST.get('school_id')
            if school_id and str(school_id).isdigit():
                try:
                    request.current_school = School.objects.filter(id=int(school_id)).first()
                except DatabaseError:
                    request.current_school = None

        return self.get_response(request)


def redirect_to_login(request):
    login_url = reverse('login')
    return redirect(login_url + '?blocked=1')
