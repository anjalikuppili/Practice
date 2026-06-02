import liveshare.routing
import employee_chat.routing

websocket_urlpatterns = (
    liveshare.routing.websocket_urlpatterns +
    employee_chat.routing.websocket_urlpatterns
)
