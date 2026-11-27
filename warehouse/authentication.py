import hashlib
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from .models import LoginSession


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class BearerAuthentication(BaseAuthentication):
    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts:
            return None
        if len(parts) != 2 or parts[0].lower() != b'bearer':
            raise AuthenticationFailed('Invalid authorization header.')
        try:
            session = LoginSession.objects.select_related('user').get(token_hash=digest(parts[1].decode()))
        except (LoginSession.DoesNotExist, UnicodeDecodeError):
            raise AuthenticationFailed('Session is invalid. Please sign in again.')
        if session.expires_at <= timezone.now() or not session.user.is_active:
            raise AuthenticationFailed('Session expired or access removed. Please sign in again.')
        return session.user, session

    def authenticate_header(self, request):
        return 'Bearer'
