from django.db import models


class School(models.Model):
    name = models.CharField(max_length=200)
    # ... other school fields

    def __str__(self):
        return self.name


class SchoolPaymentConfig(models.Model):
    PAYMENT_CHOICES = [
        ('TILL', 'Till'),
        ('PAYBILL', 'Paybill'),
    ]

    school = models.OneToOneField(School, on_delete=models.CASCADE)
    payment_type = models.CharField(max_length=10, choices=PAYMENT_CHOICES, blank=True)
    till_number = models.CharField(max_length=50, blank=True)
    paybill_number = models.CharField(max_length=50, blank=True)
    bank_account = models.CharField(max_length=50, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.school.name} payments"