from .models import DeviceToken, UserNotification
from django.utils import timezone
from datetime import timedelta
from loginapp.models import Token



ROLE_URL_MAP = {
    "leave": {
        "admin": "/appliedleaves",
        "employee": "/emp-applied-leaves",
        "tele_caller": "/telecaller-applied-leaves",
        "trainee": "/trainee-leave-overview",
        "default": "/appliedleaves",
    },
    "task": {
        "admin": "/tasks",
        "employee": "/emp-list-task",
        "tele_caller": "/telecallertasks",
        "trainee": "/traineetasks",
        "default": "/tasks",
    },
    "ticket": {
        "admin": "/admin-support-ticket",
        "employee": "/employee-support-ticket",
        "tele_caller": "/telecaller-support-ticket",
        "trainee": "/trainee-support-ticket",
        "default": "/support-ticket",
    },
    "general": {
        "default": "/",
    },
}


def normalize_role(role):
    value = (role or "").strip().lower().replace("-", "_").replace(" ", "_")
    if value in {"telecaller", "tele_caller"}:
        return "tele_caller"
    return value


def resolve_notification_url(category=None, user=None, role=None):
    safe_category = (category or "general").strip().lower()
    safe_role = normalize_role(role or getattr(user, "role", ""))
    category_map = ROLE_URL_MAP.get(safe_category)
    if not category_map:
        return ""
    return category_map.get(safe_role) or category_map.get("default") or ""


def _stringify_payload(payload):
    return {str(k): str(v) for k, v in payload.items() if v is not None}

def is_user_active(user, active_window_seconds=90):
    token = Token.objects.filter(user=user).first()
    if not token or not token.last_seen_at:
        return False

    return token.last_seen_at >= timezone.now() - timedelta(seconds=active_window_seconds)


def notify_user(
    user,
    message,
    category="general",
    url=None,
    object_id=None,
    title=None,
    push_data=None,
    task=None,
    trainee_task=None,
    telecaller_task=None,
    send_push=True,
    data=None,
):
    """
    Creates DB notification with category/url/object_id and sends Firebase push.
    """
    safe_category = (category or "general").strip().lower()

    related_id = object_id
    if related_id is None and task is not None:
        related_id = task.id
    elif related_id is None and trainee_task is not None:
        related_id = trainee_task.id
    elif related_id is None and telecaller_task is not None:
        related_id = telecaller_task.id

    if task is not None or trainee_task is not None or telecaller_task is not None:
        safe_category = "task"

    resolved_url = (url or "").strip()
    if not resolved_url:
        resolved_url = resolve_notification_url(category=safe_category, user=user)

    notification = UserNotification.objects.create(
        user=user,
        message=message,
        is_read=False,
        category=safe_category,
        object_id=related_id,
        url=resolved_url or None,
        task=task,
        trainee_task=trainee_task,
        telecaller_task=telecaller_task,
    )

    payload = {}
    if isinstance(data, dict):
        payload.update(data)
    if isinstance(push_data, dict):
        payload.update(push_data)
    payload.setdefault("category", safe_category)
    if related_id is not None:
        payload.setdefault("object_id", str(related_id))
    else:
        payload.setdefault("object_id", "")

    if send_push and DeviceToken.objects.filter(user=user).exists():
        from .push import send_push_to_users
        send_push_to_users(
            users=[user],
            title=title or "New Notification",
            body=message,
            data_payload=_stringify_payload(payload),
        )
        

           
            


    return notification
