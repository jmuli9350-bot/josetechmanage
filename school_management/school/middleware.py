from django.db import DatabaseError
from .models import School

class SchoolMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        # For now, get the first school in the database
        # Later you can change this to use subdomains
        school = School.objects.first()
        request.current_school = school
        return self.get_response(request)