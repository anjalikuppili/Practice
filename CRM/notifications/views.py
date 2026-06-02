import json
from urllib.parse import urlparse

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from firebase_admin import messaging

from . import firebase_init  # noqa: F401
from .models import DeviceToken, UserNotification
from .utils import resolve_notification_url

User = get_user_model()


@csrf_exempt
@login_required
def save_fcm_token(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8"))
            fcm_token = data.get("fcm_token")
        except Exception:
            fcm_token = request.POST.get("fcm_token")

        if not fcm_token:
            return JsonResponse({"error": "No FCM token provided"}, status=400)

        try:
            # Reassign token to current user if it exists for another user
            # Token is unique, so update_or_create handles the reassignment safely.
            DeviceToken.objects.update_or_create(
                token=fcm_token,
                defaults={"user": request.user},
            )

            # Store in session for cleanup on logout
            request.session["fcm_token"] = fcm_token

            return JsonResponse({"success": True})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=500)

    return JsonResponse({"error": "Invalid request"}, status=400)


@csrf_exempt
@login_required
def mark_all_notifications_read(request):
    if request.method != "POST":
        return JsonResponse({"status": "error", "error": "POST required"}, status=400)

    updated = UserNotification.objects.filter(
        user=request.user,
        is_read=False,
    ).update(is_read=True)
    return JsonResponse({"status": "ok", "updated": updated, "unread_count": 0})


@csrf_exempt
@login_required
def mark_notification_read(request, notification_id):
    if request.method != "POST":
        return JsonResponse({"status": "error", "error": "POST required"}, status=400)

    try:
        notification = UserNotification.objects.get(id=notification_id, user=request.user)
        notification.is_read = True
        notification.save(update_fields=["is_read"])

        unread_count = UserNotification.objects.filter(
            user=request.user,
            is_read=False,
        ).count()

        return JsonResponse({"status": "ok", "unread_count": unread_count})
    except UserNotification.DoesNotExist:
        return JsonResponse({"status": "error", "error": "Notification not found"}, status=404)


@login_required
def get_notifications(request):
    notifications = UserNotification.objects.filter(user=request.user).order_by("-created_at")
    unread_count = notifications.filter(is_read=False).count()

    # Limit to top 50 for performance during polling
    notifications_list = notifications[:50]

    data = []
    for notif in notifications_list:
        data.append(
            {
                "id": notif.id,
                "message": notif.message,
                "is_read": notif.is_read,
                "created_at": notif.created_at.strftime("%Y-%m-%dT%H:%M:%SZ"),

                "category": notif.category,
                "url": notif.url,
                "object_id": notif.object_id,
            }
        )

    return JsonResponse({"notifications": data, "unread_count": unread_count})


def _safe_internal_url(raw_url):
    
    url = (raw_url or "").strip()
    if not url:
        return ""

    if url.startswith("http://") or url.startswith("https://"):
        parsed = urlparse(url)
        if parsed.netloc:
            return ""
        url = parsed.path

    if not url.startswith("/"):
        url = f"/{url}"

    return url


@login_required
def open_notification(request, notif_id):
    notif = get_object_or_404(UserNotification, id=notif_id, user=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])

    saved_url = _safe_internal_url(notif.url)
    if saved_url:
        return redirect(saved_url)

    fallback_url = ""
    if notif.category:
        fallback_url = resolve_notification_url(category=notif.category, user=request.user)

    return redirect(fallback_url or "/dashboard")


@login_required
def delete_notifications(request):
    """
    Bulk-delete notifications owned by the requesting user.
    Only touches UserNotification rows — never tasks, leaves, tickets, etc.
    """
    if request.method != "POST":
        return JsonResponse({"status": "error", "error": "POST required"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, Exception):
        return JsonResponse({"status": "error", "error": "Invalid JSON"}, status=400)

    ids = body.get("ids", [])
    if not ids or not isinstance(ids, list):
        return JsonResponse({"status": "error", "error": "No IDs provided"}, status=400)

    # Coerce to ints, silently drop anything non-numeric
    safe_ids = []
    for raw in ids:
        try:
            safe_ids.append(int(raw))
        except (TypeError, ValueError):
            pass

    if not safe_ids:
        return JsonResponse({"status": "error", "error": "No valid IDs provided"}, status=400)

    # Ownership-scoped deletion — ONLY UserNotification rows for this user
    deleted_count, _ = UserNotification.objects.filter(
        id__in=safe_ids,
        user=request.user,
    ).delete()

    # Return the IDs that were actually deleted (intersection of requested + owned)
    # We can't know exactly which were deleted after the fact, so return the safe_ids
    # that existed — the frontend removes only what the backend confirms.
    unread_count = UserNotification.objects.filter(
        user=request.user,
        is_read=False,
    ).count()

    return JsonResponse({
        "status": "ok",
        "deleted": deleted_count,
        "deleted_ids": safe_ids,
        "unread_count": unread_count,
    })
