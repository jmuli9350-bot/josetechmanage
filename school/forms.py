from django import forms
from django.core.exceptions import ValidationError
from decimal import Decimal
from .models import (
    School, SMSProvider, SMSRate, SMSTransaction, SMSMessage, SMSTemplate
)


# ==================== SITE ADMIN SMS FORMS ====================

class SMSProviderForm(forms.ModelForm):
    """Form for configuring SMS Provider"""
    class Meta:
        model = SMSProvider
        fields = ['provider_name', 'api_key', 'api_secret', 'sender_id', 'base_url', 'is_active', 'notes']
        widgets = {
            'provider_name': forms.Select(attrs={
                'class': 'form-control',
                'required': True,
            }),
            'api_key': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter API Key',
                'required': True,
            }),
            'api_secret': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter API Secret (if required)',
            }),
            'sender_id': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., SchoolSMS or +254712345678',
                'required': True,
            }),
            'base_url': forms.URLInput(attrs={
                'class': 'form-control',
                'placeholder': 'https://api.provider.com/send',
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Additional notes about this provider',
            }),
        }
    
    def clean(self):
        cleaned_data = super().clean()
        provider_name = cleaned_data.get('provider_name')
        base_url = cleaned_data.get('base_url')
        
        if provider_name == 'custom' and not base_url:
            raise ValidationError("Base URL is required for custom SMS providers.")
        
        return cleaned_data


class AdminSMSProviderRechargeForm(forms.Form):
    """Form for adding SMS balance to the site admin provider wallet."""
    phone_number = forms.CharField(
        max_length=20,
        label='BrightPay phone number',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '0712345678 or 254712345678',
            'required': True,
        }),
    )
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        label='Top-up amount (KES)',
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0.01',
            'placeholder': 'Amount in KES',
            'required': True,
        }),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Reason or reference for this top-up',
        }),
    )

    def clean_phone_number(self):
        phone_number = self.cleaned_data['phone_number'].strip().replace(' ', '')
        if phone_number.startswith('+254'):
            phone_number = phone_number[1:]
        elif phone_number.startswith('0'):
            phone_number = '254' + phone_number[1:]
        if len(phone_number) != 12 or not phone_number.startswith('254') or not phone_number.isdigit():
            raise ValidationError('Enter a valid Kenyan M-Pesa number, for example 0712345678.')
        return phone_number


class SMSRateForm(forms.ModelForm):
    """Form for setting SMS rates"""
    class Meta:
        model = SMSRate
        fields = ['rate_per_sms', 'minimum_recharge', 'maximum_recharge', 'is_active', 'notes']
        widgets = {
            'rate_per_sms': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.0001',
                'min': '0',
                'placeholder': 'e.g., 1.50 (cost per SMS)',
                'required': True,
            }),
            'minimum_recharge': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Minimum recharge amount',
                'required': True,
            }),
            'maximum_recharge': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Maximum recharge amount',
                'required': True,
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Notes about this rate',
            }),
        }
    
    def clean(self):
        cleaned_data = super().clean()
        rate_per_sms = cleaned_data.get('rate_per_sms')
        minimum_recharge = cleaned_data.get('minimum_recharge')
        maximum_recharge = cleaned_data.get('maximum_recharge')
        
        if rate_per_sms and rate_per_sms <= 0:
            raise ValidationError("SMS rate must be greater than 0.")
        
        if minimum_recharge and maximum_recharge:
            if minimum_recharge >= maximum_recharge:
                raise ValidationError("Minimum recharge must be less than maximum recharge.")
        
        return cleaned_data


class SMSTransactionApprovalForm(forms.ModelForm):
    """Form for approving SMS wallet recharge transactions"""
    class Meta:
        model = SMSTransaction
        fields = ['status', 'notes']
        widgets = {
            'status': forms.Select(attrs={
                'class': 'form-control',
                'required': True,
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Add notes about this transaction',
            }),
        }


class AdminSMSWalletRechargeForm(forms.Form):
    """Form for site admins to credit a school's SMS wallet."""
    school = forms.ModelChoiceField(
        queryset=School.objects.filter(is_active=True).order_by('name'),
        empty_label='Select a school',
        widget=forms.Select(attrs={'class': 'form-select', 'required': True}),
    )
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0.01',
            'placeholder': 'Amount in KES',
            'required': True,
        }),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Reason or reference for this credit',
        }),
    )

    def clean_amount(self):
        amount = self.cleaned_data['amount']
        rate = SMSRate.objects.filter(is_active=True).first()
        if rate and amount < rate.minimum_recharge:
            raise ValidationError(f'Minimum recharge is KES {rate.minimum_recharge}.')
        if rate and amount > rate.maximum_recharge:
            raise ValidationError(f'Maximum recharge is KES {rate.maximum_recharge}.')
        return amount


# ==================== SCHOOL ADMIN SMS FORMS ====================

class SMSWalletRechargeForm(forms.Form):
    """Form for school admin to request SMS wallet recharge"""
    PAYMENT_METHOD_CHOICES = [
        ('mpesa', 'M-Pesa'),
        ('bank_transfer', 'Bank Transfer'),
        ('card', 'Credit/Debit Card'),
    ]
    
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=0,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0',
            'placeholder': 'Amount to recharge',
            'required': True,
        })
    )

    phone_number = forms.CharField(
        max_length=20,
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '+254 7XX XXX XXX',
            'required': True,
        })
    )
    
    payment_method = forms.ChoiceField(
        choices=PAYMENT_METHOD_CHOICES,
        widget=forms.Select(attrs={
            'class': 'form-control',
            'required': True,
        })
    )
    
    reference_code = forms.CharField(
        max_length=50,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Reference/Receipt number (if applicable)',
        })
    )
    
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Additional notes',
        })
    )
    
    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0:
            raise ValidationError("Amount must be greater than 0.")
        return amount


class SendSMSForm(forms.ModelForm):
    """Form for sending SMS"""
    
    RECIPIENT_CHOICES = [
        ('single', 'Single Phone Number'),
        ('class', 'All Students in a Class'),
        ('department', 'All Staff in a Department'),
        ('all_students', 'All Students'),
        ('all_teachers', 'All Teachers'),
        ('all_parents', 'All Parents'),
        ('parents_of_class', 'Parents of Class'),
    ]
    
    recipient_type_display = forms.ChoiceField(
        choices=RECIPIENT_CHOICES,
        label='Send To',
        widget=forms.RadioSelect(attrs={
            'class': 'form-check-input',
        })
    )
    
    single_phone = forms.CharField(
        required=False,
        label='Phone Number',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '+254712345678 or 0712345678',
            'id': 'single_phone',
        })
    )
    
    class_name = forms.CharField(
        required=False,
        label='Select Class',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., Form 1, Form 4A',
            'id': 'class_name',
        })
    )
    
    department = forms.CharField(
        required=False,
        label='Select Department',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., English, Mathematics',
            'id': 'department',
        })
    )
    
    use_template = forms.BooleanField(
        required=False,
        label='Use Template',
        widget=forms.CheckboxInput(attrs={
            'class': 'form-check-input',
        })
    )
    
    template = forms.ModelChoiceField(
        required=False,
        queryset=SMSTemplate.objects.none(),
        label='Select Template',
        widget=forms.Select(attrs={
            'class': 'form-control',
            'id': 'template',
        })
    )
    
    class Meta:
        model = SMSMessage
        fields = ['message_text', 'subject']
        widgets = {
            'subject': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'SMS Subject (optional)',
            }),
            'message_text': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 5,
                'placeholder': 'Type your SMS message here...',
                'maxlength': '1600',
                'id': 'message_text',
            }),
        }
    
    def __init__(self, school=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            self.fields['template'].queryset = SMSTemplate.objects.filter(school=school, is_active=True)
        
        self.fields['message_text'].label = "Message"
    
    def clean(self):
        cleaned_data = super().clean()
        recipient_type = cleaned_data.get('recipient_type_display')
        message_text = cleaned_data.get('message_text')
        
        if not message_text or len(message_text.strip()) == 0:
            raise ValidationError("Message text cannot be empty.")
        
        if recipient_type == 'single':
            if not cleaned_data.get('single_phone'):
                raise ValidationError("Please enter a phone number for single SMS sending.")
        
        elif recipient_type == 'class':
            if not cleaned_data.get('class_name'):
                raise ValidationError("Please select a class.")
        
        elif recipient_type == 'department':
            if not cleaned_data.get('department'):
                raise ValidationError("Please select a department.")
        
        return cleaned_data


class SMSTemplateForm(forms.ModelForm):
    """Form for creating/editing SMS templates"""
    class Meta:
        model = SMSTemplate
        fields = ['name', 'description', 'template_text', 'category', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Student Absence Notification',
                'required': True,
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Describe when this template is used',
            }),
            'template_text': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 5,
                'placeholder': 'Template text. Use {{student_name}}, {{parent_name}}, {{amount}}, {{date}}, {{reason}} etc.',
                'required': True,
            }),
            'category': forms.Select(attrs={
                'class': 'form-control',
                'required': True,
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
        }
    
    def clean_template_text(self):
        template_text = self.cleaned_data['template_text']
        if not template_text or len(template_text.strip()) == 0:
            raise ValidationError("Template text cannot be empty.")
        if len(template_text) > 1600:
            raise ValidationError("Template text is too long (max 1600 characters for multi-part SMS).")
        return template_text


class BulkSMSForm(forms.Form):
    """Form for bulk SMS sending"""
    BULK_TYPE_CHOICES = [
        ('pending_fees', 'Students with Pending Fees'),
        ('absent_today', 'Absent Students Today'),
        ('event_announcement', 'Event Announcement'),
        ('exam_results', 'Exam Results'),
        ('transport_alert', 'Transport Alert'),
        ('custom_list', 'Custom Phone List (CSV)'),
    ]
    
    bulk_type = forms.ChoiceField(
        choices=BULK_TYPE_CHOICES,
        widget=forms.Select(attrs={
            'class': 'form-control',
            'required': True,
        })
    )
    
    message = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 5,
            'placeholder': 'SMS message to send to all recipients',
            'maxlength': '1600',
            'required': True,
        })
    )
    
    phone_list = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 5,
            'placeholder': 'Paste phone numbers (one per line) or CSV format',
            'id': 'phone_list',
        })
    )
    
    dry_run = forms.BooleanField(
        required=False,
        label='Preview only (do not send)',
        widget=forms.CheckboxInput(attrs={
            'class': 'form-check-input',
        })
    )
    
    def clean(self):
        cleaned_data = super().clean()
        bulk_type = cleaned_data.get('bulk_type')
        message = cleaned_data.get('message')
        phone_list = cleaned_data.get('phone_list')
        
        if not message or len(message.strip()) == 0:
            raise ValidationError("Message cannot be empty.")
        
        if bulk_type == 'custom_list' and (not phone_list or len(phone_list.strip()) == 0):
            raise ValidationError("Please provide phone numbers for custom list.")
        
        return cleaned_data
