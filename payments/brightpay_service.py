import requests
from django.conf import settings

try:
    from .brightpay_stub import BrightPayStub
except Exception:
    BrightPayStub = None

# If using the stub in development, create a single shared instance so
# payments initiated in one request can be verified in subsequent requests.
_BRIGHTPAY_STUB_INSTANCE = BrightPayStub() if BrightPayStub is not None else None


class BrightPayService:
    """Client for BrightPay payment gateway using the user-provided endpoints.

    By default the class uses the local stub. To use the real BrightPay API,
    set `BRIGHTPAY_USE_STUB = False` and configure the following settings:
      - BRIGHTPAY_API_PAY_URL
      - BRIGHTPAY_API_STATUS_URL
      - BRIGHTPAY_API_KEY

    For convenience during initial setup this service falls back to the
    endpoint and API key provided during integration: the Supabase function
    URLs and key.
    """

    DEFAULT_PAY_URL = 'https://ftwbfezbikovfzfbxvnn.supabase.co/functions/v1/endpoint-pay'
    DEFAULT_STATUS_URL = 'https://ftwbfezbikovfzfbxvnn.supabase.co/functions/v1/endpoint-status'
    DEFAULT_API_KEY = 'bp_ep_115064236a9d73c3'

    @staticmethod
    def normalize_phone_number(phone_number):
        if phone_number is None:
            return ''

        phone = str(phone_number).strip().replace(' ', '').replace('-', '')
        if not phone:
            return ''

        if phone.startswith('+254'):
            phone = phone[1:]
        if phone.startswith('254'):
            return phone
        if phone.startswith('0'):
            return '254' + phone[1:]
        if len(phone) == 9 and phone.startswith('7'):
            return '254' + phone
        return phone

    def __init__(self):
        allow_stub = getattr(settings, 'ALLOW_BRIGHTPAY_STUB', False)
        self.use_stub = getattr(settings, 'BRIGHTPAY_USE_STUB', False) and allow_stub
        if self.use_stub:
            if _BRIGHTPAY_STUB_INSTANCE is None:
                raise RuntimeError('BrightPayStub is not available')
            self._client = _BRIGHTPAY_STUB_INSTANCE
            return

        # Real client configuration
        self.api_pay_url = getattr(settings, 'BRIGHTPAY_API_PAY_URL', self.DEFAULT_PAY_URL)
        self.api_status_url = getattr(settings, 'BRIGHTPAY_API_STATUS_URL', self.DEFAULT_STATUS_URL)
        self.api_key = getattr(settings, 'BRIGHTPAY_API_KEY', self.DEFAULT_API_KEY)

        missing = [n for n, v in {
            'BRIGHTPAY_API_PAY_URL': self.api_pay_url,
            'BRIGHTPAY_API_STATUS_URL': self.api_status_url,
            'BRIGHTPAY_API_KEY': self.api_key,
        }.items() if not v]
        if missing:
            raise Exception(f"Missing BrightPay config: {', '.join(missing)}")

    def initiate_payment(self, phone_number, amount, reference, callback_url=None):
        """Initiate a payment request.

        Returns the gateway response as a dict. The Supabase BrightPay function
        expects JSON: { amount, phone_number, external_reference }
        and returns: { success: true, transaction_id, checkout_id }
        """
        if getattr(settings, 'BRIGHTPAY_USE_STUB', False) and not getattr(settings, 'ALLOW_BRIGHTPAY_STUB', False):
            raise RuntimeError('BrightPay stub mode is disabled. Configure a real BRIGHTPAY API or explicitly allow the stub in settings.')

        normalized_phone = self.normalize_phone_number(phone_number)

        if self.use_stub:
            return self._client.initiate_payment(normalized_phone, amount, reference, callback_url)

        payload = {
            'amount': float(amount),
            'phone_number': normalized_phone,
            'external_reference': reference,
        }

        headers = {
            'Content-Type': 'application/json',
            'x-api-key': self.api_key,
        }

        resp = requests.post(self.api_pay_url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        return resp.json()

    def verify_payment(self, checkout_id):
        """Poll the status endpoint for the given checkout_id.

        Calls the status endpoint with `?checkout_id=` and header x-api-key.
        Returns the parsed JSON response which should include at least
        `status` (PENDING|COMPLETED|FAILED) and other fields like `mpesa_receipt`.
        """
        if self.use_stub:
            return self._client.verify_payment(checkout_id)

        headers = {'x-api-key': self.api_key}
        params = {'checkout_id': checkout_id}
        resp = requests.get(self.api_status_url, headers=headers, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def handle_callback(self, data):
        # The Supabase BrightPay functions in this integration are polled-based
        # and do not push webhooks to us. This method remains for completeness.
        if self.use_stub:
            return data
        raise NotImplementedError('BrightPay webhooks not implemented for this integration')
