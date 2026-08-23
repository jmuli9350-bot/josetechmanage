from django.urls import path
from . import views

app_name = 'payments'

urlpatterns = [
    path('brightpay/initiate/', views.initiate_brightpay, name='brightpay_initiate'),
    path('brightpay/status/', views.status_brightpay, name='brightpay_status'),
    path('brightpay/checkout/', views.brightpay_checkout, name='brightpay_checkout'),
]
from django.urls import path
from . import views

app_name = 'payments'

# Combined payment URL patterns for students and staff
urlpatterns += [
    # Student-facing endpoints
    path('student/initiate-mpesa/', views.student_initiate_mpesa_payment, name='student_initiate_mpesa'),
    path('pay/<int:student_id>/', views.initiate_payment, name='initiate_payment'),
    path('history/<int:student_id>/', views.payment_history, name='payment_history'),

    # Staff/clerk endpoints
    path('initiate-mpesa/', views.initiate_mpesa_payment, name='initiate_mpesa'),
    path('initiate-swiftwallet/', views.initiate_swiftwallet_payment, name='initiate_swiftwallet'),

    # Callback endpoints
    path('mpesa-callback/', views.mpesa_callback, name='mpesa_callback'),
    path('swiftwallet-callback/', views.swiftwallet_callback, name='swiftwallet_callback'),
    path('callback/', views.payment_callback, name='payment_callback'),
]