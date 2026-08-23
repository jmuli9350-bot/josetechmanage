from django.test import SimpleTestCase, override_settings

from payments.swiftwallet_service import SwiftWalletService


@override_settings(SWIFTWALLET_USE_STUB=True)
class SwiftWalletStubTests(SimpleTestCase):

    def test_get_access_token_returns_stub(self):
        svc = SwiftWalletService()
        token = svc.get_access_token()
        self.assertIsInstance(token, str)
        self.assertTrue(token.startswith('stub-access-token-'))

    def test_initiate_payment_returns_expected_structure(self):
        svc = SwiftWalletService()
        resp = svc.initiate_payment('0712345678', 1500, 42)
        self.assertIsInstance(resp, dict)
        self.assertEqual(resp.get('status'), 'success')
        self.assertIn('payment_id', resp)
        self.assertIn('reference', resp)
        self.assertEqual(resp.get('phone_number').startswith('254'), True)
        self.assertEqual(resp.get('amount'), '1500')
*** End Patch