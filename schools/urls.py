from django.urls import path, include
from django.contrib import admin
from . import views

urlpatterns = [
    path('admin/', admin.site.urls),  # Django's default admin
    path('', views.index, name='schools_index'),
    path('payment-config/', views.payment_config, name='schools_payment_config'),
]
