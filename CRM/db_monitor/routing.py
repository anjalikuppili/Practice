from django.urls import path
from .consumers import DBMonitorConsumer

websocket_urlpatterns = [
    path('ws/db-monitor/', DBMonitorConsumer.as_asgi()),
]