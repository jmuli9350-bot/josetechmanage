import datetime
import uuid


class BrightPayStub:
    """Deterministic stub client for BrightPay used in development and tests.

    Mirrors the intended real client surface: `get_access_token`, `initiate_payment`,
    `verify_payment`, and `get_stub_payment`.
    """

    def __init__(self):
        self._payments = {}

    def get_access_token(self):
        return "stub-brightpay-token-" + uuid.uuid4().hex

    def initiate_payment(self, phone_number, amount, reference, callback_url=None):
        if isinstance(phone_number, str) and phone_number.startswith('0'):
            phone_number = '254' + phone_number[1:]

        payment_id = uuid.uuid4().hex
        ref = reference or f"BRIGHT-{int(datetime.datetime.utcnow().timestamp())}"

        resp = {
            'status': 'accepted',
            'payment_id': payment_id,
            'reference': ref,
            'phone_number': phone_number,
            'amount': str(amount),
            'message': 'Stubbed BrightPay payment request accepted',
        }

        self._payments[payment_id] = resp
        return resp

    def verify_payment(self, payment_id):
        # Return a completed result for any known stubbed payment
        p = self._payments.get(payment_id)
        if not p:
            return {'status': 'not_found'}
        # Simulate success
        p['status'] = 'completed'
        p['verified_at'] = datetime.datetime.utcnow().isoformat()
        return p

    def get_stub_payment(self, payment_id):
        return self._payments.get(payment_id)
