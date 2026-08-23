import json

from django.test import TestCase, RequestFactory

from school.models import Payment, School, User, SchoolSettings, Package
from payments.models import MpesaPayment
from payments.views import mpesa_callback


class MpesaCallbackPaymentReferenceTest(TestCase):
    def setUp(self):
        self.school = School.objects.create(name='Test School', is_active=True)
        self.student = User.objects.create_user(
            username='student1',
            password='TestPass123',
            role='student',
            school=self.school,
            first_name='Jane',
            last_name='Doe',
            admission_number='ADM-001',
            class_name='Grade 1',
            birth_certificate_number='BC-001',
        )
        self.payment = Payment.objects.create(
            student=self.student,
            amount='100.00',
            payment_method='mpesa',
            payer_name='Jane Doe',
            phone_number='0712345678',
            reference_number='',
            receipt_number='RCP-TEST-001',
            recorded_by=self.student,
        )
        self.mpesa_payment = MpesaPayment.objects.create(
            student=self.student,
            amount='100.00',
            phone_number='0712345678',
            checkout_request_id='ws_CO_123',
            merchant_request_id='merchant_123',
            status='pending',
            metadata={'payment_id': self.payment.id},
        )

    def test_mpesa_callback_updates_linked_payment_reference(self):
        request = RequestFactory().post(
            '/payments/mpesa-callback/',
            data=json.dumps({
                'Body': {
                    'stkCallback': {
                        'ResultCode': 0,
                        'ResultDesc': 'The service request is processed successfully.',
                        'CheckoutRequestID': 'ws_CO_123',
                        'CallbackMetadata': {
                            'Item': [
                                {'Name': 'Amount', 'Value': 100.00},
                                {'Name': 'MpesaReceiptNumber', 'Value': 'QWERTY123'},
                            ]
                        },
                    }
                }
            }),
            content_type='application/json',
        )

        response = mpesa_callback(request)

        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.reference_number, 'QWERTY123')


class WelcomePageContactSettingsTest(TestCase):
    def test_welcome_page_uses_saved_contact_details(self):
        SchoolSettings.objects.create(
            school_phone='+254 700 112 233',
            support_whatsapp='+254 799 123 456',
            school_email='support@example.com',
            footer_text='Welcome to EduSMART',
        )

        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '+254 799 123 456')
        self.assertContains(response, '+254 700 112 233')
        self.assertContains(response, 'support@example.com')


class PackageFeatureChecklistTest(TestCase):
    def test_package_feature_options_include_default_and_saved_features(self):
        package = Package.objects.create(
            name='Enterprise',
            price='12000.00',
            duration_days=30,
            description='[x] Student performance analytics\n[ ] Parent portal\n[x] Custom feature',
        )

        feature_items = package.get_available_feature_items()
        feature_texts = [item['text'] for item in feature_items]

        self.assertIn('Student performance analytics', feature_texts)
        self.assertIn('Fee management', feature_texts)
        self.assertIn('Parent portal', feature_texts)
        self.assertIn('Custom feature', feature_texts)


class SiteAdminDeleteUserTest(TestCase):
    def setUp(self):
        self.school = School.objects.create(name='Test School', is_active=True)
        self.site_admin = User.objects.create_user(
            username='siteadmin',
            password='StrongPass123',
            role='site_admin',
            school=self.school,
            first_name='Site',
            last_name='Admin',
        )
        self.student = User.objects.create_user(
            username='student1',
            password='StrongPass123',
            role='student',
            school=self.school,
            first_name='Student',
            last_name='User',
        )

    def test_site_admin_can_delete_user_from_admin_panel(self):
        self.client.force_login(self.site_admin)

        response = self.client.post(f'/superadmin/Admin Panel/users/{self.student.id}/delete/', follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(pk=self.student.pk).exists())
