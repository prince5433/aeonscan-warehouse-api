from django.urls import include, path
from warehouse.views import health

urlpatterns = [path('', health), path('health/', health), path('api/', include('warehouse.urls'))]
