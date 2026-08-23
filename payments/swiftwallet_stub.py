import datetime
import uuid

class SwiftWalletStub:
    """A safe, deterministic stub client for SwiftWallet used in development and tests.

    Methods mirror the real client surface used by the app: `get_access_token` and
    `initiate_payment`. Responses are predictable and contain fields the app expects.
    """

    def __init__(self):
        # In-memory store of initiated payments for inspection in tests
        self._payments = {}

    def get_access_token(self):
        """Return a fake access token."""
        return "stub-access-token-" + uuid.uuid4().hex

    def initiate_payment(self, phone_number, amount, student_id):
        """Simulate initiating a payment and return a predictable response dict.

        Args:
            phone_number (str): customer phone number
            amount (Decimal|int|str): amount to charge
            student_id (int): application reference

        Returns:
            dict: simulated API response
        """
        # Normalize phone
        if isinstance(phone_number, str) and phone_number.startswith('0'):
            phone_number = '254' + phone_number[1:]

        ref = f"STUB-{student_id}-{int(datetime.datetime.utcnow().timestamp())}"
        payment_id = uuid.uuid4().hex

        resp = {
            'status': 'success',
            'payment_id': payment_id,
            'reference': ref,
            'phone_number': phone_number,
            'amount': str(amount),
            'message': 'Stubbed payment request accepted',
        }

        # store for retrieval in tests
        self._payments[payment_id] = resp
        return resp

    def get_stub_payment(self, payment_id):
        return self._payments.get(payment_id)
