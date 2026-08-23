import requests
import base64
import datetime
from requests.auth import HTTPBasicAuth
from django.conf import settings

class MpesaService:
    """Handles all M-Pesa API interactions"""
    
    def __init__(self):
        self.consumer_key = settings.MPESA_CONSUMER_KEY
        self.consumer_secret = settings.MPESA_CONSUMER_SECRET
        self.shortcode = settings.MPESA_SHORTCODE
        self.passkey = settings.MPESA_PASSKEY
        self.callback_url = settings.MPESA_CALLBACK_URL
        self.env = settings.MPESA_ENV
        self.validate_config()
        
        if self.env == 'sandbox':
            self.base_url = "https://sandbox.safaricom.co.ke"
        else:
            self.base_url = "https://api.safaricom.co.ke"

    def validate_config(self):
        missing = [
            name for name, value in {
                'MPESA_CONSUMER_KEY': self.consumer_key,
                'MPESA_CONSUMER_SECRET': self.consumer_secret,
                'MPESA_PASSKEY': self.passkey,
                'MPESA_CALLBACK_URL': self.callback_url,
            }.items() if not value
        ]
        if missing:
            raise Exception(
                f"Missing M-Pesa config: {', '.join(missing)}. "
                "Copy .env.example to .env and set the values, or export them in your environment."
            )
    
    def get_access_token(self):
        """Get OAuth token from Safaricom"""
        api_url = f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials"
        
        response = requests.get(
            api_url,
            auth=HTTPBasicAuth(self.consumer_key, self.consumer_secret)
        )
        
        if response.status_code == 200:
            return response.json()['access_token']
        raise Exception(
            f"Failed to get token ({response.status_code}): {response.text}"
        )
    
    def generate_password(self):
        """Generate password for STK push"""
        timestamp = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
        password_str = f"{self.shortcode}{self.passkey}{timestamp}"
        password = base64.b64encode(password_str.encode()).decode('utf-8')
        return password, timestamp
    
    def stk_push(self, phone_number, amount, account_reference, transaction_desc):
        """Initiate STK Push to customer's phone"""
        # Format phone number (254XXXXXXXXX)
        if phone_number.startswith('0'):
            phone_number = '254' + phone_number[1:]
        elif phone_number.startswith('+'):
            phone_number = phone_number[1:]
        
        access_token = self.get_access_token()
        password, timestamp = self.generate_password()
        
        headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json'
        }
        
        payload = {
            'BusinessShortCode': self.shortcode,
            'Password': password,
            'Timestamp': timestamp,
            'TransactionType': 'CustomerPayBillOnline',
            'Amount': int(amount),
            'PartyA': phone_number,
            'PartyB': self.shortcode,
            'PhoneNumber': phone_number,
            'CallBackURL': self.callback_url,
            'AccountReference': account_reference,
            'TransactionDesc': transaction_desc
        }
        
        api_url = f"{self.base_url}/mpesa/stkpush/v1/processrequest"
        response = requests.post(api_url, json=payload, headers=headers)
        
        return response.json()