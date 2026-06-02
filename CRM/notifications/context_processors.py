# notifications/context_processors.py

from .models import UserNotification

def notifications_context(request):
    if request.user.is_authenticated:

        notifications_qs = UserNotification.objects.filter(
            user=request.user
        ).only(
            "id",
            "message",
            "is_read",
            "created_at",
            "url",
            "category",
            "object_id"
        ).order_by("-created_at")

        notifications = notifications_qs[:10]

        unread_count = notifications_qs.filter(
            is_read=False
        ).count()

    else:
        notifications = []
        unread_count = 0

    return {
        "notifications": notifications,
        "unread_count": unread_count,
    }