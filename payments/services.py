# This is where the STK Push logic lives
def send_stk_push(phone, amount, school_config, reference):
    """
    Sends STK Push via SwiftWallet
    Works for BOTH Till and Paybill schools
    """
    if school_config.payment_type == 'TILL':
        # Build payload for Till
        payload = {...}
    else:
        # Build payload for Paybill
        payload = {...}
    
    # Call SwiftWallet API
    response = requests.post(SWIFTWALLET_URL, json=payload)
    return response

def verify_payment(transaction_id):
    """Check payment status from SwiftWallet"""
    pass

def handle_callback(data):
    """Process payment confirmation from SwiftWallet"""
    pass