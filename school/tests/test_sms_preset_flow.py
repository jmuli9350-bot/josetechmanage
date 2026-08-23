from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from school.communication_service import CommunicationService
from school.models import (
    SMSProvider,
    SMSRate,
    SMSTransaction,
    SMSMessage,
    School,
    SchoolSMSWallet,
    StudentBalance,
    User,
)


class SendSmsPresetSelectionTest(TestCase):
    def setUp(self):
        self.school = School.objects.create(name='Preset School', is_active=True)
        self.admin = User.objects.create_user(
            username='schooladmin',
            password='TestPass123',
            role='school_admin',
            school=self.school,
            first_name='School',
            last_name='Admin',
        )
        self.admin.is_staff = True
        self.admin.save()
        SchoolSMSWallet.objects.create(school=self.school, balance_amount=500, sms_balance=50)

    def test_send_sms_view_sets_preset_selection_from_query_string(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('send_sms'), {'preset': 'fee_reminder', 'audience': 'parents'})

        self.assertEqual(response.status_code, 200)
        self.assertIn('preset_selection', response.context)
        self.assertEqual(response.context['preset_selection']['label'], 'Fee Reminder to Students/Parents')
        self.assertEqual(response.context['preset_selection']['selected_audience'], 'parents')
        self.assertEqual(response.context['form'].initial.get('recipient_type_display'), 'all_parents')

    def test_sms_hub_page_has_send_sms_choice_modal(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('sms_hub'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="smsTypeModal"')
        self.assertContains(response, 'Proceed to Send')
        self.assertContains(response, 'results')
        self.assertContains(response, 'fee_reminder')
        self.assertContains(response, 'attendance')
        self.assertContains(response, 'meeting')

    def test_successful_send_calls_provider_and_deducts_one_credit(self):
        SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='api-key',
            api_secret='username',
            sender_id='SCHOOL',
            is_active=True,
        )
        self.client.force_login(self.admin)
        with patch.object(
            CommunicationService,
            'send_sms_result',
            return_value={
                'success': True,
                'provider_message_id': 'AT-1',
                'provider_status': 'Sent',
                'error': '',
            },
        ) as send_sms:
            response = self.client.post(reverse('send_sms'), {
                'recipient_type_display': 'single',
                'single_phone': '0712345678',
                'message_text': 'Test message',
                'subject': '',
            })

        self.assertEqual(
            response.status_code,
            302,
            [str(message) for message in response.context['messages']] if response.context else response.content,
        )
        send_sms.assert_called_once_with('0712345678', 'Test message')
        self.assertEqual(SMSMessage.objects.get().status, 'sent')
        sent_message = SMSMessage.objects.get()
        wallet = SchoolSMSWallet.objects.get(school=self.school)
        self.assertEqual(sent_message.cost, Decimal('0'))
        self.assertEqual(wallet.balance_amount, Decimal('500'))
        self.assertEqual(wallet.total_sms_spent, Decimal('0'))
        self.assertEqual(wallet.sms_balance, 49)

    def test_zero_credit_wallet_redirects_to_purchase_without_sending(self):
        wallet = SchoolSMSWallet.objects.get(school=self.school)
        wallet.sms_balance = 0
        wallet.save(update_fields=['sms_balance'])
        self.client.force_login(self.admin)
        with patch.object(CommunicationService, 'send_sms_result') as send_sms:
            response = self.client.post(reverse('send_sms'), {
                'recipient_type_display': 'single',
                'single_phone': '0712345678',
                'message_text': 'Test message',
                'subject': '',
            })

        self.assertRedirects(response, reverse('recharge_sms_wallet'))
        send_sms.assert_not_called()

    def test_provider_failure_marks_message_failed_and_refunds_reserved_credit(self):
        SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='api-key',
            api_secret='username',
            sender_id='SCHOOL',
            is_active=True,
        )
        self.client.force_login(self.admin)
        with patch.object(
            CommunicationService,
            'send_sms_result',
            return_value={
                'success': False,
                'provider_message_id': '',
                'provider_status': 'failed',
                'error': 'Provider rejected the message.',
            },
        ) as send_sms:
            response = self.client.post(reverse('send_sms'), {
                'recipient_type_display': 'single',
                'single_phone': '0712345678',
                'message_text': 'Test message',
                'subject': '',
            })

        self.assertEqual(response.status_code, 302)
        send_sms.assert_called_once()
        message = SMSMessage.objects.get()
        self.assertEqual(message.status, 'failed')
        self.assertIn('Provider rejected', message.error_message)
        self.assertEqual(SchoolSMSWallet.objects.get(school=self.school).sms_balance, 50)

    def test_invalid_phone_is_failed_without_calling_provider_or_blocking_flow(self):
        SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='api-key',
            api_secret='username',
            sender_id='SCHOOL',
            is_active=True,
        )
        self.client.force_login(self.admin)
        with patch.object(CommunicationService, 'send_sms_result') as send_sms:
            response = self.client.post(reverse('send_sms'), {
                'recipient_type_display': 'single',
                'single_phone': '0600123456',
                'message_text': 'Test message',
                'subject': '',
            })

        self.assertEqual(response.status_code, 302)
        send_sms.assert_not_called()
        message = SMSMessage.objects.get()
        self.assertEqual(message.status, 'failed')
        self.assertEqual(message.provider_status, 'invalid_phone')
        self.assertIn('Invalid Kenyan', message.error_message)
        self.assertEqual(SchoolSMSWallet.objects.get(school=self.school).sms_balance, 50)

    def test_mixed_provider_results_charge_only_successful_recipients(self):
        SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='api-key',
            api_secret='username',
            sender_id='SCHOOL',
            is_active=True,
        )
        for index in range(2):
            User.objects.create_user(
                username=f'campaign_teacher_{index}',
                password='TestPass123',
                role='teacher',
                school=self.school,
                phone_number=f'+25471100000{index}',
            )
        self.client.force_login(self.admin)
        with patch.object(
            CommunicationService,
            'send_sms_result',
            side_effect=[
                {'success': True, 'provider_message_id': 'AT-1', 'provider_status': 'Sent', 'error': ''},
                {'success': False, 'provider_message_id': '', 'provider_status': 'failed', 'error': 'Rejected'},
            ],
        ):
            response = self.client.post(reverse('send_sms'), {
                'recipient_type_display': 'all_teachers',
                'message_text': 'Test message',
                'subject': '',
            })

        self.assertEqual(response.status_code, 302)
        statuses = list(SMSMessage.objects.values_list('status', flat=True))
        self.assertCountEqual(statuses, ['sent', 'failed'])
        self.assertEqual(SchoolSMSWallet.objects.get(school=self.school).sms_balance, 49)

    def test_campaign_is_blocked_when_total_sms_parts_exceed_wallet(self):
        SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='api-key',
            api_secret='username',
            sender_id='SCHOOL',
            is_active=True,
        )
        wallet = SchoolSMSWallet.objects.get(school=self.school)
        wallet.sms_balance = 500
        wallet.save(update_fields=['sms_balance'])
        for index in range(100):
            User.objects.create_user(
                username=f'campaign_student_{index}',
                password='TestPass123',
                role='student',
                school=self.school,
                admission_number=f'CAMPAIGN-{index}',
                parent_phone=f'+25470000{index:04d}',
                parent_name=f'Parent {index}',
            )

        self.client.force_login(self.admin)
        with patch.object(CommunicationService, 'send_sms_result') as send_sms:
            response = self.client.post(reverse('send_sms'), {
                'recipient_type_display': 'all_parents',
                'message_text': 'A' * 1600,
                'subject': '',
            })

        self.assertRedirects(response, reverse('send_sms'))
        send_sms.assert_not_called()
        wallet.refresh_from_db()
        self.assertEqual(wallet.sms_balance, 500)

    def test_sms_hub_results_modal_uses_parent_phone_and_popup_selection(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('sms_hub'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="resultsStudentsModal"')
        self.assertContains(response, 'Parent Phone')
        self.assertNotContains(response, 'Select students to send results')

    def test_admin_send_results_accepts_selected_student_ids_and_redirects_to_sms_flow(self):
        self.client.force_login(self.admin)
        student = User.objects.create_user(
            username='resultstudent',
            password='TestPass123',
            role='student',
            school=self.school,
            first_name='Result',
            last_name='Student',
            admission_number='ADM-1001',
            class_name='Grade 7',
            parent_phone='+254712345678',
            birth_certificate_number='BC-1001',
        )

        response = self.client.post(reverse('admin_send_results'), {'student_ids': [str(student.id)]})

        self.assertEqual(response.status_code, 302)
        self.assertIn(f'{reverse("send_sms")}?' , response.url)
        self.assertIn('preset=results', response.url)
        self.assertIn(f'students={student.id}', response.url)

    def test_admin_send_results_has_custom_format_button_and_placeholders(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('admin_send_results'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Format')
        self.assertContains(response, '{subject_lines}')
        self.assertContains(response, '{mean}')
        self.assertContains(response, '{class_position}')

    def test_admin_send_attendance_has_filter_and_format_placeholders(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('admin_send_attendance'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Filter')
        self.assertContains(response, '{attendance_percentage}')
        self.assertContains(response, '{present_sessions}')
        self.assertContains(response, '{total_sessions}')
        self.assertContains(response, 'Format')

    def test_fee_reminder_page_uses_student_balance_amount_due(self):
        self.client.force_login(self.admin)
        student = User.objects.create_user(
            username='fee_student',
            password='TestPass123',
            role='student',
            school=self.school,
            first_name='Fee',
            last_name='Student',
            admission_number='ADM-2001',
            class_name='Grade 4',
            parent_phone='+254798765432',
            birth_certificate_number='BC-2001',
        )
        StudentBalance.objects.create(student=student, amount_due=Decimal('1500.00'))

        response = self.client.get(reverse('admin_send_fee_reminder'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'KES 1500.00')
        self.assertContains(response, 'Fee Student')

    def test_status_view_renders_status_column_for_results_attendance_and_fee(self):
        self.client.force_login(self.admin)
        student = User.objects.create_user(
            username='status_student',
            password='TestPass123',
            role='student',
            school=self.school,
            first_name='Status',
            last_name='Student',
            admission_number='ADM-3001',
            class_name='Grade 5',
            parent_phone='+254700000001',
            birth_certificate_number='BC-3001',
        )
        StudentBalance.objects.create(student=student, amount_due=Decimal('875.50'))

        results_response = self.client.get(reverse('admin_send_results'), {'students': str(student.id), 'status': '1'})
        attendance_response = self.client.get(reverse('admin_send_attendance'), {'students': str(student.id), 'status': '1'})
        fee_response = self.client.get(reverse('admin_send_fee_reminder'), {'students': str(student.id), 'status': '1'})

        self.assertEqual(results_response.status_code, 200)
        self.assertContains(results_response, 'Status')
        self.assertContains(results_response, 'completed')

        self.assertEqual(attendance_response.status_code, 200)
        self.assertContains(attendance_response, 'Status')
        self.assertContains(attendance_response, 'waiting')

        self.assertEqual(fee_response.status_code, 200)
        self.assertContains(fee_response, 'Status')
        self.assertContains(fee_response, 'failed')

    def test_school_sms_purchase_reduces_site_provider_sms_stock(self):
        school = School.objects.create(name='Tenant School', is_active=True)
        wallet = SchoolSMSWallet.objects.create(school=school, balance_amount=0, sms_balance=0)
        provider = SMSProvider.objects.create(
            provider_name='africastalking',
            api_key='demo-key',
            sender_id='JOSETECH_APP',
            balance_amount=Decimal('1000.00'),
            sms_balance=500,
            is_active=True,
        )
        SMSRate.objects.create(
            rate_per_sms=Decimal('2.00'),
            minimum_recharge=Decimal('100.00'),
            maximum_recharge=Decimal('5000.00'),
            is_active=True,
        )
        transaction = SMSTransaction.objects.create(
            school=school,
            amount=Decimal('1000.00'),
            sms_credits=500,
            payment_method='mpesa',
            status='pending',
            transaction_id='TXN-SITE-1001',
            requested_by=self.admin,
        )

        with patch(
            'school.communication_service.CommunicationService.get_africastalking_balance',
            return_value=Decimal('500'),
        ):
            transaction.mark_completed(admin_user=self.admin)

        wallet.refresh_from_db()
        provider.refresh_from_db()

        self.assertEqual(wallet.balance_amount, Decimal('1000.00'))
        self.assertEqual(wallet.sms_balance, 500)
        self.assertEqual(provider.balance_amount, Decimal('1000.00'))
        self.assertEqual(provider.sms_balance, 0)
