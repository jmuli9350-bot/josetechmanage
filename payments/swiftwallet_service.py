import requests
from django.conf import settings

try:
    # Local stub lives alongside this service
    from .swiftwallet_stub import SwiftWalletStub
except Exception:
    SwiftWalletStub = None


class SwiftWalletService:
    """Handles SwiftWallet API interactions. In development/tests this can delegate
    to `SwiftWalletStub` when `settings.SWIFTWALLET_USE_STUB` is True.
    """

    def __init__(self):
        self.use_stub = getattr(settings, 'SWIFTWALLET_USE_STUB', True)
        if self.use_stub:
            if SwiftWalletStub is None:
                raise RuntimeError('SwiftWalletStub is not available')
            self._client = SwiftWalletStub()
            return

        # Real client configuration
        self.base_url = settings.SWIFTWALLET_API_URL
        self.client_id = settings.SWIFTWALLET_CLIENT_ID
        self.client_secret = settings.SWIFTWALLET_CLIENT_SECRET
        self.callback_url = settings.SWIFTWALLET_CALLBACK_URL
        self.validate_config()

    # --- real client helpers ---
    def validate_config(self):
        missing = [
            name for name, value in {
                'SWIFTWALLET_API_URL': self.base_url,
                'SWIFTWALLET_CLIENT_ID': self.client_id,
                'SWIFTWALLET_CLIENT_SECRET': self.client_secret,
                'SWIFTWALLET_CALLBACK_URL': self.callback_url,
            }.items() if not value
        ]
        if missing:
            raise Exception(
                f"Missing SwiftWallet config: {', '.join(missing)}. "
                "Copy .env.example to .env and set the values, or export them in your environment."
            )

    def get_access_token(self):
        if self.use_stub:
            return self._client.get_access_token()

        url = f"{self.base_url}/oauth/token"
        payload = {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'client_credentials'
        }
        response = requests.post(url, json=payload)
        response.raise_for_status()
        return response.json()['access_token']

    def initiate_payment(self, phone_number, amount, student_id):
        if self.use_stub:
            return self._client.initiate_payment(phone_number, amount, student_id)

        import datetime

        access_token = self.get_access_token()

        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json'
        }

        # Format phone number to international format
        if phone_number.startswith('0'):
            phone_number = '254' + phone_number[1:]

        payload = {
            'phone_number': phone_number,
            'amount': str(amount),
            'reference': f"SCHFEE-{student_id}-{datetime.datetime.now().timestamp()}",
            'callback_url': self.callback_url,
            'narration': f"School Fees Payment - Student ID: {student_id}"
        }

        url = f"{self.base_url}/api/v1/payments/request"
        response = requests.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()