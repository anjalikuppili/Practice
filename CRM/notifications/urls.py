from django.urls import path
from . import views
app_name = "notifications"
urlpatterns = [
    path("save-fcm-token/", views.save_fcm_token, name="save_fcm_token"),
    path("get_notifications/", views.get_notifications, name="get_notifications"),
    path("mark_all_notifications_read/", views.mark_all_notifications_read, name="mark_all_notifications_read"),
    path("mark-read/<int:notification_id>/", views.mark_notification_read, name="mark_notification_read"),
    path("open/<int:notif_id>/", views.open_notification, name="open_notification"),
    path("delete/", views.delete_notifications, name="delete_notifications"),
]