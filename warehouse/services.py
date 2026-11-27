from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError
from .models import Warehouse, Location, Pallet, Operation, DailyOccupancy


class Conflict(APIException):
    status_code = 409
    default_detail = 'Warehouse state changed. Refresh and try again.'


def record_occupancy():
    DailyOccupancy.objects.update_or_create(date=timezone.localdate(), defaults={
        'occupied': Pallet.objects.filter(location__isnull=False).count(), 'synthetic': False,
    })


@transaction.atomic
def load_pallet(data, actor):
    Warehouse.objects.select_for_update().get(pk=1)
    destination = data.pop('location')
    try:
        location = Location.objects.get(code=destination)
    except Location.DoesNotExist:
        raise ValidationError({'location': 'Storage location does not exist. Run setup.'})
    if Pallet.objects.filter(location=location).exists():
        raise Conflict('Destination is occupied. Choose a free location.')
    for field in ('number', 'barcode'):
        if Pallet.objects.filter(location__isnull=False, **{field: data[field]}).exists():
            raise Conflict(f'An active pallet with this {field} already exists.')
    pallet = Pallet.objects.create(location=location, **data)
    Operation.objects.create(kind='load', pallet=pallet, location=location, actor=actor)
    record_occupancy()
    return pallet


@transaction.atomic
def unload_pallet(code, pallet_id, actor):
    Warehouse.objects.select_for_update().get(pk=1)
    pallet = Pallet.objects.select_related('location').filter(location__code=code).first()
    if not pallet:
        raise Conflict('This location is already empty.')
    if pallet.id != pallet_id:
        raise Conflict('A different pallet is now at this location. Review its details before unloading.')
    location = pallet.location
    pallet.location = None
    pallet.unloaded_at = timezone.now()
    pallet.save(update_fields=['location', 'unloaded_at'])
    Operation.objects.create(kind='unload', pallet=pallet, location=location, actor=actor)
    record_occupancy()


def history():
    today = timezone.localdate()
    first = today - timedelta(days=6)
    samples = {x.date: x for x in DailyOccupancy.objects.filter(date__lte=today).order_by('date')}
    previous = DailyOccupancy.objects.filter(date__lt=first).order_by('-date').first()
    occupied = previous.occupied if previous else 0
    synthetic = previous.synthetic if previous else False
    result = []
    for offset in range(7):
        day = first + timedelta(days=offset)
        source = 'carried_forward'
        if day in samples:
            occupied, synthetic = samples[day].occupied, samples[day].synthetic
            source = 'synthetic' if synthetic else 'recorded'
        if day == today:
            occupied = Pallet.objects.filter(location__isnull=False).count()
            source = 'live'
        result.append({'date': day.isoformat(), 'occupied': occupied, 'free': 24 - occupied, 'source': source})
    return result
