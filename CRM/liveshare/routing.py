from django.urls import re_path
from .consumers import SheetConsumer

websocket_urlpatterns = [
    re_path(r"ws/liveshare/(?P<sheet_id>\d+)/$", SheetConsumer.as_asgi()),
]
