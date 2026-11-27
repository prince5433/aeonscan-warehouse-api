from django.db import IntegrityError, OperationalError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler


def exception_handler(exc, context):
    if isinstance(exc, IntegrityError):
        return Response({'detail': 'Stock changed or an active identifier already exists. Refresh and try again.'}, status=409)
    if isinstance(exc, OperationalError) and 'locked' in str(exc).lower():
        return Response({'detail': 'Warehouse is busy. Please retry the operation.'}, status=409)
    return drf_handler(exc, context)
