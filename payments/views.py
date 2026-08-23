import json
import logging
from django.http import JsonResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_GET
from django.conf import settings

from .brightpay_service import BrightPayService
from .models import PaymentTransaction
from django.utils import timezone
from django.shortcuts import render
from .models import MpesaPayment
from .mpesa_service import MpesaService


def brightpay_checkout(request):
    """Render a generic BrightPay checkout page. The student-facing view
    `school.views.brightpay_checkout_for_invoice` will render the invoice-prefilled
    checkout template instead, but leave this route for generic use.
    """
    # If invoice_id is provided, preload invoice and student info so checkout
    # is prefilled for students who clicked "Pay" from an invoice page.
    invoice_id = request.GET.get('invoice_id')
    context = {}
    if invoice_id:
        try:
            from schools.models import Invoice as SchoolsInvoice
        except Exception:
            SchoolsInvoice = None

        try:
            # Try loading invoice from the `school` app models
            from school.models import Invoice
        except Exception:
            Invoice = None

        invoice = None
        if Invoice is not None:
            invoice = Invoice.objects.filter(id=invoice_id).first()

        if invoice:
            amount = invoice.get_remaining_balance()
            phone_prefill = ''
            if request.user.is_authenticated and hasattr(request.user, 'phone_number'):
                phone_prefill = request.user.phone_number
            context.update({'invoice': invoice, 'amount': amount, 'phone_prefill': phone_prefill})

    return render(request, 'school/brightpay_checkout.html', context)

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def initiate_brightpay(request):
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except Exception:
        return HttpResponseBadRequest('Invalid JSON')

    amount = payload.get('amount')
    phone_number = payload.get('phone_number')
    external_reference = payload.get('external_reference')

    if not amount or not phone_number or not external_reference:
        return HttpResponseBadRequest('Missing required fields')

    service = BrightPayService()
    try:
        # Persist a pending PaymentTransaction record so we can track it locally
        txn = PaymentTransaction.objects.create(
            school=getattr(request, 'current_school', None),
            student=request.user if request.user.is_authenticated else None,
            amount=amount,
            phone=phone_number,
            reference=external_reference,
            status='PENDING',
        )

        resp = service.initiate_payment(phone_number=phone_number, amount=amount, reference=external_reference)
        # Attach gateway ids to our transaction record if present
        checkout_id = None
        if isinstance(resp, dict):
            # Map several possible id fields from gateway/stub
            txn.transaction_id = resp.get('transaction_id') or resp.get('checkout_id') or resp.get('checkoutId') or resp.get('checkout') or resp.get('payment_id') or resp.get('id') or txn.transaction_id
            # Some gateways return a checkout_id used for polling; prefer that if present
            checkout_id = resp.get('checkout_id') or resp.get('checkoutId') or resp.get('checkout') or resp.get('payment_id') or resp.get('transaction_id')
            if checkout_id:
                txn.transaction_id = checkout_id
        
        # Link transaction to invoice if provided
        try:
            invoice_id = payload.get('invoice_id')
            if invoice_id:
                from schools.models import Invoice
                invoice_obj = Invoice.objects.filter(id=invoice_id).first()
                if invoice_obj:
                    txn.invoice = invoice_obj
                    txn.save()
        except Exception:
            logger.exception('Failed linking transaction to invoice')
            txn.save()

        # Normalize response for frontend: include success + checkout_id for polling convenience
        normalized = {
            'success': True,
            'status': resp.get('status') if isinstance(resp, dict) else None,
            'checkout_id': checkout_id or resp.get('payment_id') if isinstance(resp, dict) else None,
            'raw': resp,
        }

        # No direct M-Pesa STK initiation here. BrightPay is the gateway for this flow.
        # The BrightPay response already carries the payment reference used for later reconciliation.
        normalized['brightpay'] = {
            'status': 'accepted',
            'reference': external_reference,
            'message': 'BrightPay handled the STK push request',
        }

        return JsonResponse(normalized)
    except Exception as exc:
        logger.exception('BrightPay initiation failed')
        return JsonResponse({'success': False, 'error': str(exc)}, status=500)


@require_GET
def status_brightpay(request):
    checkout_id = request.GET.get('checkout_id')
    if not checkout_id:
        return HttpResponseBadRequest('checkout_id required')

    service = BrightPayService()
    try:
        resp = service.verify_payment(checkout_id)

        # Update local PaymentTransaction if we can find it
        try:
            tx = PaymentTransaction.objects.filter(transaction_id=checkout_id).order_by('-created_at').first()
            if tx:
                status = (resp.get('status') or '').upper()
                if status == 'COMPLETED':
                        was_success = tx.status == 'SUCCESS'
                        tx.status = 'SUCCESS'
                        if not was_success and tx.reference.startswith('SMSRECHARGE:'):
                            from school.models import SMSProvider
                            provider_id = tx.reference.split(':')[1]
                            provider = SMSProvider.objects.filter(id=provider_id, is_active=True).first()
                            if provider:
                                provider.add_balance(tx.amount)
                        # Reconcile invoice and create Payment record
                        try:
                            if tx.invoice:
                                from schools.models import Payment as SchoolPayment, StudentBalance, Invoice as SchoolInvoice
                                invoice = tx.invoice
                                # Create school Payment record
                                receipt_number = f"RCPT-{invoice.invoice_number}-{timezone.now().strftime('%Y%m%d%H%M%S')}"
                                SchoolPayment.objects.create(
                                    invoice=invoice,
                                    student=tx.student or invoice.student,
                                    amount=tx.amount,
                                    payment_method='brightpay',
                                    payer_name=(tx.student.get_full_name() if tx.student else ''),
                                    phone_number=tx.phone,
                                    reference_number=tx.transaction_id,
                                    receipt_number=receipt_number,
                                    recorded_by=tx.student or None,
                                )

                                # Update invoice amounts
                                invoice.amount_paid += tx.amount
                                if invoice.amount_paid > invoice.total_amount:
                                    invoice.status = 'overpay'
                                elif invoice.amount_paid == invoice.total_amount:
                                    invoice.status = 'paid'
                                else:
                                    invoice.status = 'partial'
                                invoice.save()

                                # Update student balance
                                try:
                                    balance, _ = StudentBalance.objects.get_or_create(student=tx.student or invoice.student)
                                    balance.total_paid += tx.amount
                                    balance.amount_due -= tx.amount
                                    balance.last_payment_date = timezone.now()
                                    balance.save()
                                except Exception:
                                    pass
                        except Exception:
                            logger.exception('Failed to reconcile completed BrightPay transaction')
                elif status == 'FAILED':
                    tx.status = 'FAILED'
                else:
                    tx.status = status or tx.status
                tx.transaction_id = resp.get('transaction_id', tx.transaction_id)
                tx.save()
        except Exception:
            # Do not allow transaction update failures to break status responses
            logger.exception('Failed updating local transaction record')

        return JsonResponse(resp)
    except Exception as exc:
        logger.exception('BrightPay status check failed')
        return JsonResponse({'status': 'ERROR', 'error': str(exc)}, status=500)
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils import timezone
import json
from decimal import Decimal
import uuid

from .mpesa_service import MpesaService
from .swiftwallet_service import SwiftWalletService
from .models import MpesaPayment, SwiftWalletPayment
from .models import PaymentTransaction
from django.contrib.auth import get_user_model

# Avoid direct imports that may create circular dependencies at import time
try:
    from schools.models import Invoice, Payment, StudentBalance
except Exception:
    Invoice = None
    Payment = None
    StudentBalance = None

User = get_user_model()


def is_accounts_clerk(user):
    return user.role in ['accounts_clerk', 'site_admin', 'school_admin']


@login_required
def student_initiate_mpesa_payment(request):
    """Student-facing M-Pesa STK Push payment for invoices"""
    if request.user.role != 'student':
        return JsonResponse({'status': 'error', 'message': 'Access denied'}, status=403)

    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST request required'}, status=400)

    try:
        invoice_id = request.POST.get('invoice_id')
        amount = request.POST.get('amount')
        phone_number = request.POST.get('phone_number', '').strip()

        if not invoice_id or not amount or not phone_number:
            return JsonResponse({'status': 'error', 'message': 'Missing required fields'}, status=400)

        # Get invoice
        if Invoice is None:
            return JsonResponse({'status': 'error', 'message': 'Invoice model not available'}, status=500)

        invoice = get_object_or_404(Invoice, id=invoice_id, student=request.user)

        # Validate amount
        try:
            amount = Decimal(amount)
        except Exception:
            return JsonResponse({'status': 'error', 'message': 'Invalid amount'}, status=400)

        if amount <= 0:
            return JsonResponse({'status': 'error', 'message': 'Amount must be greater than zero'}, status=400)

        # Initialize M-Pesa service
        mpesa = MpesaService()

        # Generate unique reference
        account_ref = f"INV{invoice.invoice_number}-{request.user.id}"

        # Initiate STK Push
        response = mpesa.stk_push(
            phone_number=phone_number,
            amount=str(amount),
            account_reference=account_ref,
            transaction_desc=f"Invoice {invoice.invoice_number} - {request.user.get_full_name()}"
        )

        # Check response from M-Pesa
        if response.get('ResponseCode') == '0':
            # Save payment record in pending status
            payment = MpesaPayment.objects.create(
                student=request.user,
                amount=amount,
                phone_number=phone_number,
                checkout_request_id=response.get('CheckoutRequestID', ''),
                merchant_request_id=response.get('MerchantRequestID', ''),
                status='pending'
            )

            # Link to invoice
            payment.metadata = {
                'invoice_id': invoice_id,
                'invoice_number': invoice.invoice_number
            }
            payment.save()

            return JsonResponse({
                'status': 'success',
                'message': f'STK Push sent to {phone_number}. Check your phone and enter PIN to complete payment.',
                'checkout_request_id': response.get('CheckoutRequestID', '')
            })
        else:
            error_msg = response.get('ResponseDescription', 'Unknown error from M-Pesa')
            return JsonResponse({
                'status': 'error',
                'message': f'Failed to send STK Push: {error_msg}'
            }, status=400)

    except Invoice.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Invoice not found'}, status=404)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f'Error: {str(e)}'}, status=500)


@login_required
@user_passes_test(is_accounts_clerk)
def initiate_mpesa_payment(request):
    """Initiate M-Pesa STK Push payment (staff)"""
    current_school = getattr(request, 'current_school', None)
    if request.user.role != 'site_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('finance:fee_collection')

    if request.method == 'POST':
        student_id = request.POST.get('student_id')
        amount = request.POST.get('amount')
        phone_number = request.POST.get('phone_number')

        try:
            student = User.objects.get(id=student_id, role='student')
            if request.user.role != 'site_admin' and student.school_id != current_school.id:
                raise User.DoesNotExist

            # Initialize M-Pesa service
            mpesa = MpesaService()

            # Generate unique reference
            account_ref = f"SCHOOL{student.id}{uuid.uuid4().hex[:4].upper()}"

            # Initiate STK Push
            response = mpesa.stk_push(
                phone_number=phone_number,
                amount=amount,
                account_reference=account_ref,
                transaction_desc=f"School Fees - {student.get_full_name()}"
            )

            # Save payment record
            if response.get('ResponseCode') == '0':
                payment = MpesaPayment.objects.create(
                    student=student,
                    amount=amount,
                    phone_number=phone_number,
                    checkout_request_id=response['CheckoutRequestID'],
                    merchant_request_id=response['MerchantRequestID'],
                    status='pending'
                )
                messages.success(request, f"✓ STK Push sent to {phone_number}. Check your phone and enter PIN.")
            else:
                messages.error(request, f"Failed: {response.get('ResponseDescription', 'Unknown error')}")

        except User.DoesNotExist:
            messages.error(request, 'Student not found!')
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

        return redirect('finance:fee_collection')

    return redirect('finance:fee_collection')


@login_required
@user_passes_test(is_accounts_clerk)
def initiate_swiftwallet_payment(request):
    """Initiate SwiftWallet payment"""
    current_school = getattr(request, 'current_school', None)
    if request.user.role != 'site_admin' and not current_school:
        messages.error(request, 'Unable to determine your school context. Contact admin.')
        return redirect('finance:fee_collection')

    if request.method == 'POST':
        student_id = request.POST.get('student_id')
        amount = request.POST.get('amount')
        phone_number = request.POST.get('phone_number')

        try:
            student = User.objects.get(id=student_id, role='student')
            if request.user.role != 'site_admin' and student.school_id != current_school.id:
                raise User.DoesNotExist

            # Initialize SwiftWallet service
            swift = SwiftWalletService()

            # Initiate payment
            response = swift.initiate_payment(
                phone_number=phone_number,
                amount=amount,
                student_id=student.id
            )

            # Save payment record (adjust based on actual response format)
            if response.get('status') == 'success':
                payment = SwiftWalletPayment.objects.create(
                    student=student,
                    amount=amount,
                    phone_number=phone_number,
                    transaction_id=response.get('transaction_id', str(uuid.uuid4())),
                    reference=response.get('reference', ''),
                    status='pending'
                )
                messages.success(request, f"✓ Payment request sent to {phone_number}. Check your SwiftWallet app.")
            else:
                messages.error(request, f"Failed: {response.get('message', 'Unknown error')}")

        except User.DoesNotExist:
            messages.error(request, 'Student not found!')
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

        return redirect('finance:fee_collection')

    return redirect('finance:fee_collection')


@csrf_exempt
@require_http_methods(["POST"])
def mpesa_callback(request):
    """Receive M-Pesa payment confirmation from Safaricom"""
    try:
        data = json.loads(request.body)

        # Extract callback data
        result_code = data['Body']['stkCallback']['ResultCode']
        result_desc = data['Body']['stkCallback']['ResultDesc']
        checkout_request_id = data['Body']['stkCallback']['CheckoutRequestID']

        # Find the payment
        payment = MpesaPayment.objects.get(checkout_request_id=checkout_request_id)
        if payment.status == 'completed':
            return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Callback already processed'})
        payment.result_code = result_code
        payment.result_desc = result_desc

        if result_code == 0:  # Payment successful
            # Get transaction details
            callback_metadata = data['Body']['stkCallback']['CallbackMetadata']['Item']
            mpesa_receipt = next((item for item in callback_metadata if item['Name'] == 'MpesaReceiptNumber'), None)
            amount = next((item for item in callback_metadata if item['Name'] == 'Amount'), None)

            if mpesa_receipt:
                payment.mpesa_receipt_number = mpesa_receipt['Value']
            payment.status = 'completed'
            payment.save()

            if payment.metadata and payment.metadata.get('sms_provider_recharge'):
                from school.models import SMSProvider
                provider = SMSProvider.objects.filter(
                    id=payment.metadata.get('provider_id'),
                    is_active=True,
                ).first()
                if provider:
                    provider.add_balance(payment.amount)

            # Update any linked clerk payment record with the Safaricom receipt reference.
            if payment.metadata and isinstance(payment.metadata, dict):
                linked_payment_id = payment.metadata.get('payment_id')
                if linked_payment_id:
                    try:
                        linked_payment = Payment.objects.get(id=linked_payment_id)
                        if mpesa_receipt:
                            linked_payment.reference_number = mpesa_receipt['Value']
                            linked_payment.save(update_fields=['reference_number', 'updated_at'])
                    except Payment.DoesNotExist:
                        pass

            # Check if this is a student invoice payment
            if payment.metadata and isinstance(payment.metadata, dict):
                invoice_id = payment.metadata.get('invoice_id')
                if invoice_id and Invoice is not None:
                    try:
                        invoice = Invoice.objects.get(id=invoice_id, student=payment.student)
                        # Update invoice with payment
                        invoice.amount_paid += payment.amount
                        if invoice.amount_paid > invoice.total_amount:
                            invoice.status = 'overpay'
                        elif invoice.amount_paid == invoice.total_amount:
                            invoice.status = 'paid'
                        else:
                            invoice.status = 'partial'
                        invoice.save()

                        # Update student balance
                        if StudentBalance is not None:
                            balance, _ = StudentBalance.objects.get_or_create(student=payment.student)
                            balance.total_paid += payment.amount
                            balance.amount_due -= payment.amount
                            balance.last_payment_date = timezone.now()
                            balance.save()

                        # Create payment record in school app
                        if Payment is not None:
                            receipt_number = f"RCPT-{invoice.invoice_number}-{timezone.now().strftime('%Y%m%d%H%M%S')}"
                            Payment.objects.create(
                                invoice=invoice,
                                student=payment.student,
                                amount=payment.amount,
                                payment_method='mpesa',
                                payer_name=payment.student.get_full_name(),
                                phone_number=payment.phone_number,
                                reference_number=payment.mpesa_receipt_number,
                                receipt_number=receipt_number,
                                recorded_by=payment.student,
                            )
                    except Invoice.DoesNotExist:
                        pass

            # Update fee record in finance app
            try:
                from finance.models import FeeRecord, Transaction
                fee_record, created = FeeRecord.objects.get_or_create(student=payment.student)
                fee_record.amount_paid += payment.amount
                fee_record.last_payment_date = timezone.now().date()
                fee_record.update_balance()

                # Create transaction record
                Transaction.objects.create(
                    student=payment.student,
                    amount=payment.amount,
                    transaction_type='fee_payment',
                    payment_method='mpesa',
                    description=f'M-Pesa payment - Receipt: {payment.mpesa_receipt_number}',
                    receipt_number=payment.mpesa_receipt_number,
                    recorded_by=None
                )
            except Exception:
                pass
        else:
            payment.status = 'failed'
            payment.save()

        return JsonResponse({"ResultCode": 0, "ResultDesc": "Success"})

    except Exception as e:
        return JsonResponse({"ResultCode": 1, "ResultDesc": str(e)}, status=500)


@csrf_exempt
@require_http_methods(["POST"])
def swiftwallet_callback(request):
    """Receive SwiftWallet payment confirmation"""
    try:
        data = json.loads(request.body)

        # Extract transaction details (adjust based on actual SwiftWallet format)
        status = data.get('status')
        transaction_id = data.get('transaction_id')
        reference = data.get('reference')
        amount = data.get('amount')

        # Find the payment
        payment = SwiftWalletPayment.objects.get(transaction_id=transaction_id)

        if status == 'COMPLETED' or status == 'success':
            payment.status = 'completed'
            payment.swift_receipt = data.get('receipt_number', '')
            payment.save()

            # Update fee record
            try:
                from finance.models import FeeRecord, Transaction
                fee_record, created = FeeRecord.objects.get_or_create(student=payment.student)
                fee_record.amount_paid += Decimal(str(amount))
                fee_record.last_payment_date = timezone.now().date()
                fee_record.update_balance()

                # Create transaction record
                Transaction.objects.create(
                    student=payment.student,
                    amount=Decimal(str(amount)),
                    transaction_type='fee_payment',
                    payment_method='swiftwallet',
                    description=f'SwiftWallet payment - Ref: {reference}',
                    receipt_number=payment.swift_receipt,
                    recorded_by=None
                )
            except Exception:
                pass
        else:
            payment.status = 'failed'
            payment.save()

        return JsonResponse({"status": "success"})

    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)


@login_required
def initiate_payment(request, student_id):
    """Parent clicks 'Pay Fees' - sends STK Push (placeholder)."""
    # TODO: implement flow to send STK Push or swiftwallet request
    return JsonResponse({'status': 'error', 'message': 'initiate_payment not implemented'}, status=501)


def payment_callback(request):
    """SwiftWallet sends payment confirmation here"""
    # Verify the callback is from SwiftWallet
    # Update PaymentTransaction status
    # Update Student fee balance
    return JsonResponse({'status': 'error', 'message': 'payment_callback not implemented'}, status=501)


def payment_history(request, student_id):
    """Show payment history for a student"""
    return JsonResponse({'status': 'error', 'message': 'payment_history not implemented'}, status=501)
