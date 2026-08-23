"""
URL configuration for school_management project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect

urlpatterns = [
    # Disable direct access to Django admin - redirect to the custom admin UI
    path('supperadmin/', lambda request: redirect('/admins/')),
    path('admin/', lambda request: redirect('/admins/')),
    path('admin/<path:rest>/', lambda request, rest: redirect('/admins/')),
    path('', include('school.urls')),
    path('payments/', include('payments.urls')),
    path('schools/', include('schools.urls')),
    path('finance/', include('school.templates.finance.url', namespace='finance')),
]

# Serve media files during development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
