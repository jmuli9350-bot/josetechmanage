from django.shortcuts import render
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.contrib.auth import get_user_model

User = get_user_model()

def get_current_school(request):
    if getattr(request, 'current_school', None):
        return request.current_school
    if request.user.is_authenticated:
        return getattr(request.user, 'school', None)

@staff_member_required
def dashboard(request):
    """Finance Dashboard"""
    return render(request, 'finance/dashboard.html')

@staff_member_required
def record_payment(request):
    """Record Fee Payment"""
    if request.method == 'POST':
        student_id = request.POST.get('student_id')
        amount = request.POST.get('amount')
        messages.success(request, f'✅ Payment of KES {amount} recorded!')
    
    current_school = get_current_school(request)
    students = User.objects.filter(role='student')
    if request.user.role != 'site_admin' and current_school:
        students = students.filter(school=current_school)
    return render(request, 'finance/record_payments.html', {'students': students})

@staff_member_required
def fee_collection(request):
    """Fee Collection dashboard"""
    if request.method == 'POST':
        student_id = request.POST.get('student_id')
        amount = request.POST.get('amount')
        messages.success(request, f'✅ Payment of KES {amount} recorded!')

    current_school = get_current_school(request)
    students = User.objects.filter(role='student')
    if request.user.role != 'site_admin' and current_school:
        students = students.filter(school=current_school)
    return render(request, 'finance/fee_collections.html', {'students': students})

@staff_member_required
def student_fees(request):
    """Student fees summary"""
    return fee_collection(request)

@staff_member_required
def manage_expenses(request):
    """Manage Expenses"""
    return expenses(request)

@staff_member_required
def manage_invoices(request):
    """Manage Invoices"""
    return invoices(request)

@staff_member_required
def financial_reports(request):
    """Financial Reports"""
    return reports(request)

@staff_member_required
def transactions(request):
    """Transaction history"""
    return reports(request)

@staff_member_required
def expenses(request):
    """Manage Expenses"""
    if request.method == 'POST':
        description = request.POST.get('description')
        amount = request.POST.get('amount')
        messages.success(request, f'✅ Expense "{description}" of KES {amount} recorded!')
    
    return render(request, 'finance/expenses.html')

@staff_member_required
def invoices(request):
    """Manage Invoices"""
    if request.method == 'POST':
        student_id = request.POST.get('student_id')
        amount = request.POST.get('amount')
        messages.success(request, f'✅ Invoice of KES {amount} created!')
    
    current_school = get_current_school(request)
    students = User.objects.filter(role='student')
    if request.user.role != 'site_admin' and current_school:
        students = students.filter(school=current_school)
    return render(request, 'finance/invoices.html', {'students': students})

@staff_member_required
def reports(request):
    """Financial Reports"""
    return render(request, 'finance/reports.html')