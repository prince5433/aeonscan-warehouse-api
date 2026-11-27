import os
from datetime import timedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from warehouse.models import User, Warehouse, Location, Pallet, Operation, Shuttle, DailyOccupancy


class Command(BaseCommand):
    help = 'Idempotent demo setup. Requires all six EVAL_* credential environment variables.'

    @transaction.atomic
    def handle(self, *args, **options):
        credentials = []
        for role in ('admin', 'auditor', 'technician'):
            prefix = f'EVAL_{role.upper()}'
            username, password = os.environ.get(f'{prefix}_USERNAME'), os.environ.get(f'{prefix}_PASSWORD')
            if not username or not password:
                raise CommandError(f'Set {prefix}_USERNAME and {prefix}_PASSWORD. No default passwords exist.')
            if not 12 <= len(password) <= 128 or any(c.isspace() for c in password):
                raise CommandError(f'{prefix}_PASSWORD must be 12–128 characters without whitespace.')
            credentials.append((role, username, password))
        if len({x[1] for x in credentials}) != 3 or len({x[2] for x in credentials}) != 3:
            raise CommandError('Use three distinct usernames and three distinct passwords.')
        Warehouse.objects.get_or_create(pk=1)
        for role, username, password in credentials:
            user, _ = User.objects.get_or_create(username=username, defaults={'role': role, 'first_name': f'Demo {role.title()}'})
            user.role, user.is_active = role, True
            if not user.check_password(password):
                user.set_password(password)
                user.loginsession_set.all().delete()
            user.save()
        for row in range(1, 6):
            for col in 'ABCDE':
                if f'{col}{row}' != 'A1':
                    Location.objects.get_or_create(code=f'{col}{row}')
        Shuttle.objects.get_or_create(identifier='SH-01', defaults={'status': 'Ready', 'battery': 87})
        # Populate stock only on an untouched database. Never refill intentionally unloaded stock.
        if not Pallet.objects.exists() and not Operation.objects.exists():
            samples = [
                ('B1', 'Precision bearings', 240), ('D1', 'Control modules', 48),
                ('A2', 'Sensor assemblies', 120), ('C2', 'Hydraulic fittings', 320),
                ('E2', 'Motor housings', 64), ('B3', 'Circuit boards', 180),
                ('D3', 'Steel fasteners', 800), ('A4', 'Optical lenses', 96),
                ('C4', 'Pneumatic valves', 75), ('E4', 'Cable harnesses', 150),
            ]
            for index, (code, product, qty) in enumerate(samples, 1):
                Pallet.objects.create(number=f'PLT-{index:04}', barcode=f'890100{index:06}', product_name=product, quantity=qty, location=Location.objects.get(code=code))
        today = timezone.localdate()
        for index, count in enumerate([7, 9, 8, 12, 11, 9]):
            DailyOccupancy.objects.get_or_create(date=today-timedelta(days=6-index), defaults={'occupied': count, 'synthetic': True})
        self.stdout.write(self.style.SUCCESS('Demo accounts, warehouse and synthetic history are ready. Existing stock was preserved.'))
