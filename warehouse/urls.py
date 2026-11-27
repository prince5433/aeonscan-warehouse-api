from django.urls import path
from . import views

urlpatterns = [
    path('auth/login/', views.Login.as_view()), path('auth/me/', views.Me.as_view()),
    path('auth/logout/', views.Logout.as_view()), path('warehouse/', views.Floor.as_view()),
    path('pallets/load/', views.Load.as_view()), path('locations/<str:code>/unload/', views.Unload.as_view()),
    path('shuttle/', views.ShuttleStatus.as_view()), path('dashboard/', views.Dashboard.as_view()),
    path('users/', views.Users.as_view()), path('users/<int:pk>/', views.UserDetail.as_view()),
]
