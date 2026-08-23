from django.db import models
from django.contrib.auth.models import AbstractUser  # If you're using custom user

# ADD THIS AT THE VERY TOP OF YOUR models.py
class School(models.Model):
    name = models.CharField(max_length=200)
    subdomain = models.CharField(max_length=100, unique=True, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return self.name

# THEN ADD school field to your existing User model
# Find your User model (if you have one) and add:
class User(AbstractUser):  # Or whatever your user model is called
    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True)  # ADD THIS
    # ... your existing fields