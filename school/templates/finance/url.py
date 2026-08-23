from django.urls import path
from . import views

app_name = 'finance'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('record-payment/', views.record_payment, name='record_payment'),
    path('fee-collection/', views.fee_collection, name='fee_collection'),
    path('student-fees/', views.student_fees, name='student_fees'),
    path('expenses/', views.expenses, name='expenses'),
    path('manage-expenses/', views.manage_expenses, name='manage_expenses'),
    path('invoices/', views.invoices, name='invoices'),
    path('manage-invoices/', views.manage_invoices, name='manage_invoices'),
    path('reports/', views.reports, name='reports'),
    path('financial-reports/', views.financial_reports, name='financial_reports'),
    path('transactions/', views.transactions, name='transactions'),
]