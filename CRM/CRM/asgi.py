import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "CRM.settings")

django_asgi_app = get_asgi_application()

import liveshare.routing
import employee_chat.routing
import db_monitor.routing 

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": AuthMiddlewareStack(
        URLRouter(
            liveshare.routing.websocket_urlpatterns +
            employee_chat.routing.websocket_urlpatterns +
            db_monitor.routing.websocket_urlpatterns
        )
    ),
})
