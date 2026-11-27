from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
import os
import secrets
from django.core.management import call_command
from django.db import close_old_connections
from django.test import TransactionTestCase
from rest_framework.test import APITestCase
from .models import User, Warehouse, Location, Pallet, Operation, LoginSession
from .services import load_pallet, Conflict


class WarehouseTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        Warehouse.objects.create(pk=1)
        for code in ('B1', 'B2', 'C1'):
            Location.objects.create(code=code)
        cls.admin = User.objects.create_user(username='admin', role='admin')
        cls.tech = User.objects.create_user(username='tech', role='technician')
        cls.auditor = User.objects.create_user(username='audit', role='auditor')

    def setUp(self):
        self.client.force_authenticate(self.tech)

    def data(self, **overrides):
        return {'number': 'P-1', 'barcode': 'BC-1', 'product_name': 'Test modules', 'quantity': 4, 'location': 'B1', **overrides}

    def test_load_and_unload_are_audited_and_preserve_pallet(self):
        loaded = self.client.post('/api/pallets/load/', self.data(), format='json')
        self.assertEqual(loaded.status_code, 201)
        response = self.client.post('/api/locations/B1/unload/', {'pallet_id': loaded.data['id']}, format='json')
        self.assertEqual(response.status_code, 200)
        pallet = Pallet.objects.get()
        self.assertIsNone(pallet.location)
        self.assertIsNotNone(pallet.unloaded_at)
        self.assertEqual(Operation.objects.count(), 2)
        self.assertEqual(Operation.objects.first().actor, self.tech)
        self.assertEqual(self.client.get('/api/warehouse/').data['occupied'], 0)

    def test_conflicts_do_not_overwrite_or_create_audit_records(self):
        self.client.post('/api/pallets/load/', self.data(), format='json')
        response = self.client.post('/api/pallets/load/', self.data(number='OTHER', barcode='OTHER'), format='json')
        self.assertEqual(response.status_code, 409)
        duplicate = self.client.post('/api/pallets/load/', self.data(location='B2'), format='json')
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(Pallet.objects.count(), 1)
        self.assertEqual(Operation.objects.count(), 1)

    def test_stale_unload_cannot_remove_a_new_pallet(self):
        first = self.client.post('/api/pallets/load/', self.data(), format='json').data['id']
        self.client.post('/api/locations/B1/unload/', {'pallet_id': first}, format='json')
        second = self.client.post('/api/pallets/load/', self.data(), format='json').data['id']
        self.assertNotEqual(first, second)
        response = self.client.post('/api/locations/B1/unload/', {'pallet_id': first}, format='json')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Pallet.objects.get(location__code='B1').id, second)

    def test_storage_and_quantity_validation(self):
        for payload in (self.data(location='A1'), self.data(quantity=0), self.data(quantity=1.2), self.data(quantity=True), self.data(product_name='  ')):
            self.assertEqual(self.client.post('/api/pallets/load/', payload, format='json').status_code, 400)
        self.assertFalse(Pallet.objects.exists())

    def test_role_boundaries_and_anonymous_access(self):
        self.client.force_authenticate(self.auditor)
        self.assertEqual(self.client.post('/api/pallets/load/', self.data(), format='json').status_code, 403)
        self.assertEqual(self.client.post('/api/locations/B1/unload/', {'pallet_id': 1}, format='json').status_code, 403)
        self.assertEqual(self.client.get('/api/users/').status_code, 403)
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/warehouse/').status_code, 401)
        self.assertEqual(self.client.get('/health/').status_code, 200)

    def test_last_admin_guard_and_password_reset_validation(self):
        self.client.force_authenticate(self.admin)
        for payload in ({'is_active': False}, {'role': 'auditor'}):
            self.assertEqual(self.client.patch(f'/api/users/{self.admin.id}/', payload, format='json').status_code, 400)
        self.assertEqual(self.client.patch(f'/api/users/{self.tech.id}/', {'password': 'short'}, format='json').status_code, 400)

    def test_session_hash_logout_and_deactivation(self):
        self.client.force_authenticate(None)
        password = secrets.token_urlsafe(20)
        self.tech.set_password(password)
        self.tech.save()
        response = self.client.post('/api/auth/login/', {'username': 'tech', 'password': password}, format='json')
        self.assertEqual(response.status_code, 200)
        value = response.data['token']
        self.assertNotEqual(LoginSession.objects.get().token_hash, value)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {value}')
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    def test_seed_is_idempotent_and_preserves_non_demo_data(self):
        self.client.post('/api/pallets/load/', self.data(), format='json')
        variables = {}
        for role in ('ADMIN', 'AUDITOR', 'TECHNICIAN'):
            variables[f'EVAL_{role}_USERNAME'] = f'demo_{role.lower()}'
            variables[f'EVAL_{role}_PASSWORD'] = secrets.token_urlsafe(20)
        with patch.dict(os.environ, variables):
            call_command('seed_demo', verbosity=0)
            call_command('seed_demo', verbosity=0)
        self.assertEqual(User.objects.count(), 6)
        self.assertEqual(Location.objects.count(), 24)
        self.assertEqual(Pallet.objects.count(), 1)
        self.assertEqual(Operation.objects.count(), 1)

    def test_history_has_seven_days_and_live_current_value(self):
        self.client.post('/api/pallets/load/', self.data(), format='json')
        self.client.force_authenticate(self.auditor)
        response = self.client.get('/api/dashboard/')
        self.assertEqual(len(response.data['history']), 7)
        self.assertEqual(response.data['history'][-1]['occupied'], 1)
        self.assertEqual(response.data['history'][-1]['source'], 'live')
        for day in response.data['history']:
            self.assertEqual(day['occupied'] + day['free'], 24)


class ConcurrentStockTests(TransactionTestCase):
    def test_two_loads_to_one_slot_have_exactly_one_winner(self):
        Warehouse.objects.create(pk=1)
        Location.objects.create(code='B1')
        user = User.objects.create_user(username='race', role='technician')
        barrier = Barrier(2)

        def attempt(index):
            close_old_connections()
            try:
                actor = User.objects.get(pk=user.id)
                barrier.wait(timeout=10)
                load_pallet({'number': f'R-{index}', 'barcode': f'B-{index}', 'product_name': 'Race test', 'quantity': 1, 'location': 'B1'}, actor)
                return 'loaded'
            except Conflict:
                return 'conflict'
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, (1, 2)))
        self.assertCountEqual(results, ['loaded', 'conflict'])
        self.assertEqual(Pallet.objects.filter(location__isnull=False).count(), 1)
        self.assertEqual(Operation.objects.count(), 1)
