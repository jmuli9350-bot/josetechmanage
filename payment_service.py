import requests
from decouple import config

class SwiftWalletService:
    def __init__(self):
        self.base_url = config('SWIFTWALLET_API_URL')
        self.client_id = config('SWIFTWALLET_CLIENT_ID')
        self.client_secret = config('SWIFTWALLET_CLIENT_SECRET')
        self.callback_url = config('SWIFTWALLET_CALLBACK_URL')

    def get_access_token(self):
        """Authenticate and get token for API calls"""
        url = f"{self.base_url}/oauth/token"
        payload = {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'client_credentials'
        }
        response = requests.post(url, json=payload)
        response.raise_for_status()
        return response.json()['access_token']