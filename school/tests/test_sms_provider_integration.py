from decimal import Decimal
from unittest.mock import Mock, patch

from django.test import TestCase

from school.communication_service import CommunicationService
from school.models import SMSProvider


class ConfiguredSmsProviderTest(TestCase):
    def test_phone_validation_accepts_local_and_international_kenyan_mobile_numbers(self):
        self.assertTrue(CommunicationService.is_valid_phone_number('0712345678'))
        self.assertTrue(CommunicationService.is_valid_phone_number('+254712345678'))
        self.assertFalse(CommunicationService.is_valid_phone_number('0600123456'))
        self.assertFalse(CommunicationService.is_valid_phone_number('071234567'))
        self.assertFalse(CommunicationService.is_valid_phone_number('+15551234567'))

    def test_sms_parts_follow_gsm7_and_unicode_limits(self):
        self.assertEqual(CommunicationService.sms_parts('A' * 160), 1)
        self.assertEqual(CommunicationService.sms_parts('A' * 161), 2)
        self.assertEqual(CommunicationService.sms_parts('😀' * 70), 1)
        self.assertEqual(CommunicationService.sms_parts('😀' * 71), 2)

    def test_sms_parts_count_gsm7_extended_characters_as_two_septets(self):
        self.assertEqual(CommunicationService.sms_parts('^' * 80), 1)
        self.assertEqual(CommunicationService.sms_parts('^' * 81), 2)

    def test_africas_talking_balance_is_read_from_provider(self):
        provider = SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='database-api-key',
            api_secret='production-user',
            sender_id='JOSETECH_APP',
            is_active=True,
        )
        response = Mock(status_code=200, content=b'{"UserData":{"balance":"KES 123.45"}}')
        response.json.return_value = {'UserData': {'balance': 'KES 123.45'}}

        with patch('school.communication_service.requests.get', return_value=response) as get:
            balance = CommunicationService.get_africastalking_balance(provider)

        self.assertEqual(balance, Decimal('123.45'))
        get.assert_called_once_with(
            'https://api.africastalking.com/version1/user',
            headers={'Accept': 'application/json', 'apiKey': provider.api_key},
            params={'username': provider.api_secret},
            timeout=10,
        )

    def test_africas_talking_uses_database_provider_and_returns_message_id(self):
        provider = SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='database-api-key',
            api_secret='sandbox',
            sender_id='JOSETECH_APP',
            is_active=True,
        )
        response = Mock(status_code=201, content=b'{}')
        response.json.return_value = {
            'SMSMessageData': {
                'Recipients': [
                    {'messageId': 'AT-123', 'status': 'Sent'},
                ],
            },
        }

        with patch('school.communication_service.requests.post', return_value=response) as post:
            result = CommunicationService.send_sms_result('0712345678', 'Test message')

        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs['headers']['apiKey'], provider.api_key)
        self.assertEqual(post.call_args.kwargs['data']['username'], provider.api_secret)
        self.assertEqual(post.call_args.kwargs['data']['to'], '+254712345678')
        self.assertTrue(result['success'])
        self.assertEqual(result['provider_message_id'], 'AT-123')
        self.assertEqual(result['provider_status'], 'Sent')

    def test_custom_provider_failure_returns_error_without_raising(self):
        SMSProvider.objects.create(
            provider_name='custom',
            api_key='custom-token',
            api_secret='',
            sender_id='SCHOOL',
            base_url='https://sms.example.test/send',
            is_active=True,
        )
        response = Mock(status_code=400, content=b'{"error":"invalid recipient"}')
        response.json.return_value = {'error': 'invalid recipient'}

        with patch('school.communication_service.requests.post', return_value=response):
            result = CommunicationService.send_sms_result('+254700000001', 'Test message')

        self.assertFalse(result['success'])
        self.assertEqual(result['provider_status'], '400')
        self.assertIn('HTTP 400', result['error'])

    def test_no_active_provider_fails_closed(self):
        with patch('school.communication_service.settings.SMS_BACKEND', ''):
            result = CommunicationService.send_sms_result('+254700000001', 'Test message')

        self.assertFalse(result['success'])
        self.assertIn('No active SMS provider', result['error'])
