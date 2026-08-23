"""
Communication Service for Email and SMS
Handles sending emails and SMS messages to users
"""
import requests
from django.conf import settings
from django.core.mail import EmailMessage
import re
from decimal import Decimal, InvalidOperation


GSM_7_BASIC_CHARS = (
    '@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ !"#¤%&\'()*+,-./'
    '0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿'
    'abcdefghijklmnopqrstuvwxyzäöñüà'
)
GSM_7_EXTENDED_CHARS = '^{}\\[~]|€'


class CommunicationService:
    """Unified service for sending emails and SMS"""
    
    @staticmethod
    def normalize_phone_number(phone_number):
        """Normalize phone number to international format"""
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

    @staticmethod
    def is_valid_phone_number(phone_number):
        """Validate a Kenyan mobile number in the format Africa's Talking expects."""
        normalized = CommunicationService.normalize_phone_number(phone_number)
        return bool(re.fullmatch(r'\+254[17]\d{8}', normalized))
    
    @staticmethod
    def send_email(recipient_email, subject, message_body, html_body=None):
        """Send email to recipient
        
        Args:
            recipient_email: Email address
            subject: Email subject
            message_body: Plain text message
            html_body: HTML formatted message (optional)
        
        Returns:
            bool: True if sent successfully, False otherwise
        """
        if not recipient_email:
            return False
        
        try:
            email = EmailMessage(
                subject=subject,
                body=html_body or message_body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient_email]
            )
            if html_body:
                email.content_subtype = 'html'
            email.send(fail_silently=False)
            return True
        except Exception as e:
            print(f"Error sending email to {recipient_email}: {str(e)}")
            return False
    
    @staticmethod
    def send_sms(phone_number, message):
        """Send SMS to phone number
        
        Args:
            phone_number: Phone number to send to
            message: SMS message content
        
        Returns:
            bool: True if sent successfully, False otherwise
        """
        return CommunicationService.send_sms_result(phone_number, message)['success']

    @staticmethod
    def send_sms_result(phone_number, message):
        """Send an SMS through the active database-configured provider.

        The response shape is stable for message logging:
        ``success``, ``provider_message_id``, ``provider_status`` and ``error``.
        """
        result = {
            'success': False,
            'provider_message_id': '',
            'provider_status': '',
            'error': '',
        }
        if not phone_number or not message:
            result['error'] = 'Phone number and message are required.'
            return result

        phone_number = CommunicationService.normalize_phone_number(phone_number)
        try:
            from school.models import SMSProvider

            provider = SMSProvider.get_active_provider()
        except Exception as exc:
            result['error'] = f'Unable to load SMS provider: {exc}'
            return result

        if provider:
            return CommunicationService._send_configured_sms(provider, phone_number, message)

        backend = getattr(settings, 'SMS_BACKEND', '')
        if backend == 'console':
            print(f"[SMS] To {phone_number}: {message}")
            result['success'] = True
            result['provider_status'] = 'console'
            return result
        if backend == 'twilio':
            success = CommunicationService._send_twilio_sms(phone_number, message)
            return {
                'success': success,
                'provider_message_id': '',
                'provider_status': 'sent' if success else '',
                'error': '' if success else 'Twilio delivery failed.',
            }
        if backend == 'africastalking':
            success = CommunicationService._send_africastalking_sms(phone_number, message)
            return {
                'success': success,
                'provider_message_id': '',
                'provider_status': 'sent' if success else '',
                'error': '' if success else "Africa's Talking delivery failed.",
            }

        result['error'] = 'No active SMS provider is configured.'
        return result

    @staticmethod
    def sms_parts(message):
        """Return billable SMS parts using the configured Africa's Talking limits."""
        if not message:
            return 0
        is_unicode = any(character not in GSM_7_BASIC_CHARS + GSM_7_EXTENDED_CHARS for character in message)
        limit = 70 if is_unicode else 160
        message_units = (
            sum(2 if character in GSM_7_EXTENDED_CHARS else 1 for character in message)
            if not is_unicode else len(message)
        )
        return (message_units + limit - 1) // limit

    @staticmethod
    def _send_configured_sms(provider, phone_number, message):
        """Dispatch through the provider selected by the site administrator."""
        if provider.provider_name == 'twilio':
            return CommunicationService._send_twilio_provider(provider, phone_number, message)
        if provider.provider_name == 'africastalking':
            return CommunicationService._send_africastalking_provider(provider, phone_number, message)
        if provider.provider_name == 'nexmo':
            return CommunicationService._send_nexmo_provider(provider, phone_number, message)
        if provider.provider_name == 'custom':
            return CommunicationService._send_custom_provider(provider, phone_number, message)
        return {
            'success': False,
            'provider_message_id': '',
            'provider_status': '',
            'error': f'Unsupported SMS provider: {provider.provider_name}',
        }

    @staticmethod
    def _result_from_response(response, provider_message_id='', provider_status=''):
        result = {
            'success': response.status_code in (200, 201, 202),
            'provider_message_id': provider_message_id,
            'provider_status': provider_status or str(response.status_code),
            'error': '',
        }
        if not result['success']:
            result['error'] = f'Provider returned HTTP {response.status_code}.'
        return result

    @staticmethod
    def _send_twilio_provider(provider, phone_number, message):
        if not all([provider.api_key, provider.api_secret, provider.sender_id]):
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': 'Twilio credentials are incomplete.'}
        url = provider.base_url or f"https://api.twilio.com/2010-04-01/Accounts/{provider.api_key}/Messages.json"
        try:
            response = requests.post(
                url,
                auth=(provider.api_key, provider.api_secret),
                data={'From': provider.sender_id, 'To': phone_number, 'Body': message},
                timeout=15,
            )
            data = response.json() if response.content else {}
            return CommunicationService._result_from_response(
                response,
                provider_message_id=data.get('sid', ''),
                provider_status=data.get('status', ''),
            )
        except (requests.RequestException, ValueError) as exc:
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': str(exc)}

    @staticmethod
    def _send_africastalking_provider(provider, phone_number, message):
        if not all([provider.api_key, provider.api_secret]):
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': "Africa's Talking API key and username are required."}
        url = provider.base_url or 'https://api.africastalking.com/version1/messaging'
        payload = {
            'username': provider.api_secret,
            'to': phone_number,
            'message': message,
        }
        if provider.sender_id:
            payload['from'] = provider.sender_id
        try:
            response = requests.post(
                url,
                headers={'Accept': 'application/json', 'apiKey': provider.api_key},
                data=payload,
                timeout=15,
            )
            data = response.json() if response.content else {}
            recipients = data.get('SMSMessageData', {}).get('Recipients', [])
            recipient = recipients[0] if recipients else {}
            return CommunicationService._result_from_response(
                response,
                provider_message_id=recipient.get('messageId', ''),
                provider_status=recipient.get('status', ''),
            )
        except (requests.RequestException, ValueError, IndexError) as exc:
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': str(exc)}

    @staticmethod
    def get_africastalking_balance(provider):
        """Return the live Africa's Talking account balance, or None if unavailable."""
        if not provider or provider.provider_name != 'africastalking':
            return None
        if not all([provider.api_key, provider.api_secret]):
            return None

        url = 'https://api.africastalking.com/version1/user'
        try:
            response = requests.get(
                url,
                headers={'Accept': 'application/json', 'apiKey': provider.api_key},
                params={'username': provider.api_secret},
                timeout=10,
            )
            if response.status_code != 200:
                return None
            data = response.json()
            balance = data.get('UserData', {}).get('balance')
            if isinstance(balance, str):
                balance = balance.replace('KES', '').strip()
            return Decimal(str(balance)) if balance is not None else None
        except (requests.RequestException, ValueError, TypeError, AttributeError, InvalidOperation):
            return None

    @staticmethod
    def _send_nexmo_provider(provider, phone_number, message):
        if not all([provider.api_key, provider.api_secret, provider.sender_id]):
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': 'Vonage credentials are incomplete.'}
        url = provider.base_url or 'https://rest.nexmo.com/sms/json'
        try:
            response = requests.post(url, data={
                'api_key': provider.api_key,
                'api_secret': provider.api_secret,
                'from': provider.sender_id,
                'to': phone_number,
                'text': message,
            }, timeout=15)
            data = response.json() if response.content else {}
            message_data = (data.get('messages') or [{}])[0]
            success = response.status_code in (200, 201, 202) and message_data.get('status') == '0'
            result = CommunicationService._result_from_response(
                response,
                provider_message_id=message_data.get('message-id', ''),
                provider_status=message_data.get('status', ''),
            )
            if not success:
                result['success'] = False
                result['error'] = message_data.get('error-text', '') or result['error'] or 'Vonage rejected the message.'
            return result
        except (requests.RequestException, ValueError, IndexError) as exc:
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': str(exc)}

    @staticmethod
    def _send_custom_provider(provider, phone_number, message):
        if not provider.base_url:
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': 'Custom provider URL is required.'}
        headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
        if provider.api_key:
            headers['Authorization'] = f'Bearer {provider.api_key}'
        try:
            response = requests.post(
                provider.base_url,
                headers=headers,
                json={'to': phone_number, 'message': message, 'from': provider.sender_id},
                timeout=15,
            )
            data = response.json() if response.content else {}
            return CommunicationService._result_from_response(
                response,
                provider_message_id=data.get('message_id') or data.get('id', ''),
                provider_status=data.get('status', ''),
            )
        except (requests.RequestException, ValueError) as exc:
            return {'success': False, 'provider_message_id': '', 'provider_status': '', 'error': str(exc)}
    
    @staticmethod
    def _send_twilio_sms(phone_number, message):
        """Send SMS via Twilio"""
        try:
            account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
            auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
            from_number = getattr(settings, 'TWILIO_FROM_NUMBER', '')
            
            if not all([account_sid, auth_token, from_number]):
                print("Twilio credentials not configured")
                return False
            
            url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
            payload = {
                'From': from_number,
                'To': phone_number,
                'Body': message,
            }
            
            response = requests.post(
                url,
                auth=(account_sid, auth_token),
                data=payload,
                timeout=15
            )
            return response.status_code in (200, 201)
        except Exception as e:
            print(f"Twilio SMS error: {str(e)}")
            return False
    
    @staticmethod
    def _send_africastalking_sms(phone_number, message):
        """Send SMS via Africa's Talking using the site-wide provider config."""
        try:
            from school.models import SMSProvider

            provider = SMSProvider.objects.filter(provider_name='africastalking', is_active=True).order_by('-created_at').first()
            api_key = (provider.api_key if provider else '') or getattr(settings, 'AFRICASTALKING_API_KEY', '')
            username = (provider.api_secret if provider else '') or getattr(settings, 'AFRICASTALKING_USERNAME', '')

            env_sender_id = getattr(settings, 'AFRICASTALKING_SENDER_ID', '').strip()
            sender_id = env_sender_id or (provider.sender_id if provider else '')

            if not all([api_key, username]):
                print("Africa's Talking credentials not configured")
                return False

            url = "https://api.sandbox.africastalking.com/version1/messaging"
            headers = {
                'Accept': 'application/json',
                'Content-Type': 'application/x-www-form-urlencoded',
                'apiKey': api_key
            }
            payload = {
                'username': username,
                'to': phone_number,
                'message': message,
            }
            if sender_id:
                payload['from'] = sender_id

            response = requests.post(url, headers=headers, data=payload, timeout=15)
            return response.status_code in (200, 201)
        except Exception as e:
            print(f"Africa's Talking SMS error: {str(e)}")
            return False
    
    @staticmethod
    def send_bulk_email(recipients, subject, message_body, html_body=None):
        """Send email to multiple recipients
        
        Args:
            recipients: List of email addresses
            subject: Email subject
            message_body: Plain text message
            html_body: HTML formatted message (optional)
        
        Returns:
            dict: {'sent': count, 'failed': count, 'errors': list}
        """
        result = {'sent': 0, 'failed': 0, 'errors': []}
        
        for email in recipients:
            if CommunicationService.send_email(email, subject, message_body, html_body):
                result['sent'] += 1
            else:
                result['failed'] += 1
                result['errors'].append(f"Failed to send to {email}")
        
        return result
    
    @staticmethod
    def send_bulk_sms(phone_numbers, message):
        """Send SMS to multiple recipients
        
        Args:
            phone_numbers: List of phone numbers
            message: SMS message content
        
        Returns:
            dict: {'sent': count, 'failed': count, 'errors': list}
        """
        result = {'sent': 0, 'failed': 0, 'errors': []}
        
        for phone in phone_numbers:
            if CommunicationService.send_sms(phone, message):
                result['sent'] += 1
            else:
                result['failed'] += 1
                result['errors'].append(f"Failed to send to {phone}")
        
        return result
    
    @staticmethod
    def send_mixed(recipients_list, subject, message_body, delivery_method='email', html_body=None):
        """Send to multiple recipients with specified delivery method
        
        Args:
            recipients_list: List of dicts with 'email' and/or 'phone' keys
            subject: Message subject
            message_body: Message content
            delivery_method: 'email', 'sms', or 'both'
            html_body: HTML formatted message (optional, for email only)
        
        Returns:
            dict: {'sent': count, 'failed': count, 'details': dict}
        """
        result = {'sent': 0, 'failed': 0, 'details': {}}
        
        for recipient in recipients_list:
            email = recipient.get('email', '')
            phone = recipient.get('phone', '')
            recipient_id = recipient.get('id', email or phone)
            
            sent = False
            
            if delivery_method in ['email', 'both'] and email:
                if CommunicationService.send_email(email, subject, message_body, html_body):
                    sent = True
            
            if delivery_method in ['sms', 'both'] and phone:
                if CommunicationService.send_sms(phone, message_body[:160]):  # SMS limit
                    sent = True
            
            if sent:
                result['sent'] += 1
            else:
                result['failed'] += 1
                result['details'][recipient_id] = 'Failed to send'
        
        return result
