import secrets
from datetime import timedelta
from django.contrib.auth import authenticate
from django.db import connection, transaction
from django.http import JsonResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from .authentication import digest
from .models import User, LoginSession, Warehouse, Location, Pallet, Operation, Shuttle
from .permissions import StockAccess, AuditAccess, AdminAccess
from .serializers import UserSerializer, PalletSerializer, LoadSerializer, OperationSerializer
from .services import load_pallet, unload_pallet, history


def health(request):
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
    return JsonResponse({'status': 'ok', 'service': 'Aeon Warehouse API'})


class Login(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request):
        if not isinstance(request.data, dict):
            raise ValidationError({'detail': 'Send a JSON object with username and password.'})
        username, password = request.data.get('username'), request.data.get('password')
        if not isinstance(username, str) or not isinstance(password, str) or len(username) > 150 or len(password) > 128:
            raise ValidationError({'detail': 'Enter a valid username and password.'})
        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response({'detail': 'Invalid username or password.'}, status=401)
        LoginSession.objects.filter(expires_at__lte=timezone.now()).delete()
        token = secrets.token_urlsafe(48)
        LoginSession.objects.create(user=user, token_hash=digest(token), expires_at=timezone.now() + timedelta(hours=8))
        return Response({'token': token, 'user': UserSerializer(user).data})


class Me(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class Logout(APIView):
    def post(self, request):
        request.auth.delete()
        return Response(status=204)


class Floor(APIView):
    def get(self, request):
        pallets = Pallet.objects.filter(location__isnull=False).select_related('location')
        by_code = {p.location.code: PalletSerializer(p).data for p in pallets}
        return Response({
            'name': Warehouse.objects.get(pk=1).name,
            'capacity': 24, 'occupied': len(by_code), 'free': 24-len(by_code),
            'locations': [{'code': f'{col}{row}', 'is_transfer': col == 'A' and row == 1,
                           'pallet': by_code.get(f'{col}{row}')} for row in range(1, 6) for col in 'ABCDE'],
            'server_time': timezone.now().isoformat(),
        })


class Load(APIView):
    permission_classes = [StockAccess]

    def post(self, request):
        serializer = LoadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet = load_pallet(dict(serializer.validated_data), request.user)
        return Response(PalletSerializer(pallet).data, status=status.HTTP_201_CREATED)


class Unload(APIView):
    permission_classes = [StockAccess]

    def post(self, request, code):
        pallet_id = request.data.get('pallet_id')
        if isinstance(pallet_id, bool) or not isinstance(pallet_id, int):
            raise ValidationError({'pallet_id': 'An integer pallet ID is required to prevent stale unloads.'})
        unload_pallet(code, pallet_id, request.user)
        return Response({'detail': 'Pallet returned through A1 and removed from stock.'})


class ShuttleStatus(APIView):
    def get(self, request):
        shuttle = Shuttle.objects.first()
        return Response({'identifier': shuttle.identifier, 'status': shuttle.status, 'battery': shuttle.battery})


class Dashboard(APIView):
    permission_classes = [AuditAccess]

    def get(self, request):
        pallets = Pallet.objects.filter(location__isnull=False).select_related('location').order_by('location__code')
        return Response({'history': history(), 'pallets': PalletSerializer(pallets, many=True).data,
                         'operations': OperationSerializer(Operation.objects.select_related('pallet', 'location', 'actor')[:30], many=True).data})


class Users(APIView):
    permission_classes = [AdminAccess]

    def get(self, request):
        return Response(UserSerializer(User.objects.order_by('username'), many=True).data)

    def post(self, request):
        serializer = UserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=201)


class UserDetail(APIView):
    permission_classes = [AdminAccess]

    @transaction.atomic
    def patch(self, request, pk):
        # Use the same singleton lock so concurrent admin changes cannot remove all admins.
        Warehouse.objects.select_for_update().get(pk=1)
        user = User.objects.filter(pk=pk).first()
        if user is None:
            return Response({'detail': 'User not found.'}, status=404)
        serializer = UserSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        attrs = serializer.validated_data
        removes_admin = attrs.get('role', user.role) != 'admin' or not attrs.get('is_active', user.is_active)
        if user.role == 'admin' and user.is_active and removes_admin and not User.objects.filter(role='admin', is_active=True).exclude(pk=user.pk).exists():
            raise ValidationError({'detail': 'Keep at least one active admin.'})
        serializer.save()
        return Response(serializer.data)
