from django.urls import path
from dashboard_base import views

urlpatterns = [
    path('', views.dashboard, name='sidebar'),  
]