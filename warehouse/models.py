from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        AUDITOR = 'auditor', 'Auditor'
        TECHNICIAN = 'technician', 'Technician'
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.TECHNICIAN)


class LoginSession(models.Model):
    token_hash = models.CharField(max_length=64, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()


class Warehouse(models.Model):
    # The single warehouse row also serializes stock mutations on PostgreSQL.
    name = models.CharField(max_length=80, default='IIT Bombay · Warehouse 01')


class Location(models.Model):
    code = models.CharField(max_length=2, unique=True)

    class Meta:
        ordering = ['code']
        constraints = [models.CheckConstraint(condition=Q(code__regex=r'^(A[2-5]|[B-E][1-5])$'), name='valid_storage_code')]


class Pallet(models.Model):
    number = models.CharField(max_length=64)
    barcode = models.CharField(max_length=128)
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    location = models.OneToOneField(Location, null=True, blank=True, on_delete=models.PROTECT, related_name='pallet')
    loaded_at = models.DateTimeField(auto_now_add=True)
    unloaded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0) & Q(quantity__lte=1000000), name='valid_quantity'),
            models.UniqueConstraint(fields=['number'], condition=Q(location__isnull=False), name='unique_active_number'),
            models.UniqueConstraint(fields=['barcode'], condition=Q(location__isnull=False), name='unique_active_barcode'),
        ]


class Operation(models.Model):
    kind = models.CharField(max_length=6, choices=[('load', 'Load'), ('unload', 'Unload')])
    pallet = models.ForeignKey(Pallet, on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']


class DailyOccupancy(models.Model):
    date = models.DateField(unique=True)
    occupied = models.PositiveSmallIntegerField()
    synthetic = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(occupied__lte=24), name='capacity_24')]


class Shuttle(models.Model):
    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=32, default='Ready')
    battery = models.PositiveSmallIntegerField(default=87)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(battery__lte=100), name='battery_100')]
