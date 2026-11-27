from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from .models import User, Pallet, Operation


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, max_length=128, trim_whitespace=False)

    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'role', 'is_active', 'password']
        read_only_fields = ['id']

    def validate(self, attrs):
        password = attrs.get('password')
        if self.instance is None and not password:
            raise serializers.ValidationError({'password': 'A password is required.'})
        if password is not None:
            user = self.instance or User(username=attrs.get('username', ''))
            try:
                validate_password(password, user)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({'password': exc.messages})
            if any(c.isspace() for c in password):
                raise serializers.ValidationError({'password': 'Whitespace is not allowed.'})
        return attrs

    def create(self, validated_data):
        password = validated_data.pop('password')
        return User.objects.create_user(password=password, **validated_data)

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if password is not None:
            instance.set_password(password)
        instance.save()
        if password is not None or not instance.is_active:
            instance.loginsession_set.all().delete()
        return instance


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source='location.code', read_only=True)

    class Meta:
        model = Pallet
        fields = ['id', 'number', 'barcode', 'product_name', 'quantity', 'location', 'loaded_at']


class LoadSerializer(serializers.Serializer):
    number = serializers.CharField(max_length=64)
    barcode = serializers.CharField(max_length=128)
    product_name = serializers.CharField(max_length=120)
    quantity = serializers.IntegerField(min_value=1, max_value=1000000)
    location = serializers.RegexField(r'^[A-E][1-5]$')

    def validate_quantity(self, value):
        # Reject JSON booleans and fractional values rather than coercing them.
        raw = self.initial_data.get('quantity')
        if isinstance(raw, bool) or str(raw) not in (str(value), f'{value}.0'):
            raise serializers.ValidationError('Enter a whole number.')
        return value

    def validate_location(self, value):
        if value == 'A1':
            raise serializers.ValidationError('A1 is the transfer point, not storage.')
        return value


class OperationSerializer(serializers.ModelSerializer):
    pallet_number = serializers.CharField(source='pallet.number')
    product_name = serializers.CharField(source='pallet.product_name')
    location = serializers.CharField(source='location.code')
    actor = serializers.CharField(source='actor.username', default='System')

    class Meta:
        model = Operation
        fields = ['id', 'kind', 'pallet_number', 'product_name', 'location', 'actor', 'created_at']
