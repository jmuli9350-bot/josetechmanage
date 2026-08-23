from .models import School  # ADD THIS IMPORT AT THE TOP

def dashboard(request):
    # Get the current school
    school = School.objects.first()  # Or use request.current_school
    return render(request, 'school/dashboard.html', {
        'school': school,  # ← ADD THIS
        # ... your existing context variables
    })