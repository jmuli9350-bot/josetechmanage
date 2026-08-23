from django import forms
from .models import Transaction, Invoice, SchoolExpense, FeeDiscount
from decimal import Decimal

class FeeCollectionForm(forms.Form):
    student = forms.ModelChoiceField(queryset=None, label='Select Student')
    amount = forms.DecimalField(min_value=0.01, label='Amount (KES)')
    payment_method = forms.ChoiceField(choices=Transaction.PAYMENT_METHODS)
    notes = forms.CharField(widget=forms.Textarea, required=False)
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.fields['student'].queryset = User.objects.filter(role='student')
    
    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0:
            raise forms.ValidationError('Amount must be greater than zero')
        return amount

class InvoiceForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ['student', 'term', 'academic_year', 'due_date', 'notes']
        widgets = {
            'due_date': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

class ExpenseForm(forms.ModelForm):
    class Meta:
        model = SchoolExpense
        fields = ['description', 'amount', 'category', 'date', 'vendor_name', 'invoice_number']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'description': forms.Textarea(attrs={'rows': 2}),
        }

class DiscountForm(forms.ModelForm):
    class Meta:
        model = FeeDiscount
        fields = ['student', 'discount_type', 'percentage', 'reason', 'valid_until']
        widgets = {
            'valid_until': forms.DateInput(attrs={'type': 'date'}),
            'reason': forms.Textarea(attrs={'rows': 2}),
        }