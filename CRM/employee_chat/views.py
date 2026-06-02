import json

import redis
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    ChatAttachment,
    ChatClearHistory,
    ChatMessage,
    ChatRoom,
    ChatRoomMember,
    PinnedChat,
    PinnedMessage,
)


Employee = get_user_model()

REDIS_URL = getattr(settings, "REDIS_URL", "redis://redis:6379/0")
CHAT_ID_COUNTER = "chat:message:id_counter"
CHAT_INSERT_QUEUE = "chat:message:queue"
PRESENCE_KEY = "chat:presence:user:{user_id}"
MAX_PINNED_CHATS_PER_USER = 3
MAX_PINNED_GROUP_MESSAGES = 5
MAX_PINNED_PRIVATE_MESSAGES = 3


def _display_name(user):
    full = user.get_full_name().strip()
    if full:
        return full
    if user.first_name or user.last_name:
        return f"{user.first_name} {user.last_name}".strip()
    return getattr(user, "username", None) or getattr(user, "email", "User")


def _avatar_url(user):
    if getattr(user, "profile_image", None):
        try:
            return user.profile_image.url
        except Exception:
            pass
    if getattr(user, "image", None):
        try:
            return user.image.url
        except Exception:
            pass
    return "/static/images/default.jpg"


def _group_icon_url(room):
    if not getattr(room, "icon", None):
        return ""
    try:
        return room.icon.url
    except Exception:
        return ""


def _normalize_filter(raw_filter):
    value = (raw_filter or "").strip().lower()
    if value in {"all", "personal", "groups"}:
        return value
    return ""


def _with_filter(url, selected_filter):
    if selected_filter:
        return f"{url}?filter={selected_filter}"
    return url


def _build_private_room_key(user_a_id, user_b_id):
    small, large = sorted([int(user_a_id), int(user_b_id)])
    return f"private_{small}_{large}"


def _stable_message_id(msg):
    return msg.redis_id if msg.redis_id else msg.id


def _is_saved_messages_room(room):
    return room.room_type == "private" and room.user1_id == room.user2_id


def _message_pin_limit(room):
    if room.room_type == "group":
        return MAX_PINNED_GROUP_MESSAGES
    if room.room_type == "private":
        if _is_saved_messages_room(room):
            return None
        return MAX_PINNED_PRIVATE_MESSAGES
    return MAX_PINNED_PRIVATE_MESSAGES


def _get_redis_client():
    try:
        client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _presence_default():
    return {"status": "offline", "last_seen": None}


def get_presence_snapshot(user_ids):
    unique_ids = []
    seen = set()
    for raw_id in user_ids:
        try:
            user_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if user_id in seen:
            continue
        seen.add(user_id)
        unique_ids.append(user_id)

    if not unique_ids:
        return {}

    snapshot = {str(user_id): _presence_default() for user_id in unique_ids}
    redis_client = _get_redis_client()
    if not redis_client:
        return snapshot

    pipe = redis_client.pipeline()
    for user_id in unique_ids:
        pipe.hgetall(PRESENCE_KEY.format(user_id=user_id))
    rows = pipe.execute()

    for user_id, row in zip(unique_ids, rows):
        row = row or {}
        status = (row.get("status") or "offline").lower()
        if status not in {"online", "idle", "offline"}:
            status = "offline"
        snapshot[str(user_id)] = {
            "status": status,
            "last_seen": row.get("last_seen") or None,
        }

    return snapshot


def _message_preview(msg):
    if not msg:
        return ""
    if isinstance(msg, dict):
        if msg.get("is_deleted"):
            return "Deleted message"
        message_text = msg.get("message") or ""
        has_attachments = bool(msg.get("has_attachments"))
        if message_text and has_attachments:
            return f"{message_text[:60]} - Attachment"
        if message_text:
            return message_text[:60]
        if has_attachments:
            return "Attachment"
        return ""
    if msg.is_deleted:
        return "Deleted message"
    has_attachments = msg.attachments.exists()
    if msg.message and has_attachments:
        return f"{msg.message[:60]} - Attachment"
    if msg.message:
        return msg.message[:60]
    if has_attachments:
        return "Attachment"
    return ""


def _visible_room_messages(room, user):
    clear_at = (
        ChatClearHistory.objects.filter(room=room, user=user)
        .values_list("cleared_at", flat=True)
        .first()
    )
    qs = (
        ChatMessage.objects.filter(room=room,is_archived=False, )
        .select_related("sender", "reply_to", "reply_to__sender")
        .prefetch_related("attachments")
    )
    if clear_at:
        qs = qs.filter(created_at__gt=clear_at)
    return qs


def _last_visible_message(room, user):
    return _visible_room_messages(room, user).order_by("-created_at", "-id").first()


def _get_user_clear_map(user, room_ids):
    if not room_ids:
        return {}
    return {
        row["room_id"]: row["cleared_at"]
        for row in ChatClearHistory.objects.filter(user=user, room_id__in=room_ids).values(
            "room_id", "cleared_at"
        )
    }


def _build_room_threshold_query(room_ids, threshold_map):
    if not room_ids:
        return Q(pk__in=[])

    threshold_map = threshold_map or {}
    no_threshold_ids = []
    scoped_q = Q()

    for room_id in room_ids:
        threshold = threshold_map.get(room_id)
        if threshold:
            scoped_q |= Q(room_id=room_id, created_at__gt=threshold)
        else:
            no_threshold_ids.append(room_id)

    if no_threshold_ids:
        scoped_q |= Q(room_id__in=no_threshold_ids)

    if not scoped_q.children:
        return Q(pk__in=[])
    return scoped_q


def _aggregate_unread_counts_by_room(room_ids, threshold_map, *, sender_id, require_unseen):
    if not room_ids:
        return {}

    threshold_q = _build_room_threshold_query(room_ids, threshold_map)
    if not threshold_q.children:
        return {}

    # Performance optimization: aggregate unread counts in one grouped query.
    qs = (
        ChatMessage.objects.filter(
            room_id__in=room_ids,
            is_deleted=False,
            is_archived=False,
        )
        .exclude(sender_id=sender_id)
        .filter(threshold_q)
    )
    if require_unseen:
        qs = qs.filter(is_seen=False)

    return {
        row["room_id"]: int(row["total"])
        for row in qs.values("room_id").annotate(total=Count("id"))
        if row["total"] > 0
    }


def _get_last_visible_message_rows(room_ids, threshold_map):
    if not room_ids:
        return {}

    threshold_q = _build_room_threshold_query(room_ids, threshold_map)
    if not threshold_q.children:
        return {}

    # Performance optimization: fetch latest visible message candidates in a single query.
    rows = (
        ChatMessage.objects.filter(room_id__in=room_ids, is_archived=False)
        .filter(threshold_q)
        .annotate(
            has_attachments=Exists(
                ChatAttachment.objects.filter(message_id=OuterRef("pk"))
            )
        )
        .values("id", "redis_id", "room_id", "created_at", "message", "is_deleted", "has_attachments")
        .order_by("room_id", "-created_at", "-id")
    )

    latest_by_room = {}
    for row in rows:
        room_id = row["room_id"]
        if room_id not in latest_by_room:
            latest_by_room[room_id] = row
    return latest_by_room


def get_chat_unread_counts(user, private_rooms=None, group_memberships=None, clear_map=None):
    private_counts = {}
    group_counts = {}

    if private_rooms is None:
        private_rooms = list(
            ChatRoom.objects.filter(room_type="private")
            .filter(Q(user1_id=user.id) | Q(user2_id=user.id))
            .only("id", "user1_id", "user2_id")
        )
    else:
        private_rooms = list(private_rooms)

    if group_memberships is None:
        group_memberships = list(
            ChatRoomMember.objects.filter(user=user, room__room_type="group")
            .select_related("room")
        )
    else:
        group_memberships = list(group_memberships)

    all_room_ids = list({room.id for room in private_rooms} | {membership.room_id for membership in group_memberships})
    if clear_map is None:
        clear_map = _get_user_clear_map(user, all_room_ids)

    private_room_ids = [room.id for room in private_rooms]
    private_threshold_map = {
        room.id: clear_map.get(room.id)
        for room in private_rooms
        if clear_map.get(room.id)
    }
    private_room_unread_map = _aggregate_unread_counts_by_room(
        private_room_ids,
        private_threshold_map,
        sender_id=user.id,
        require_unseen=True,
    )
    for room in private_rooms:
        other_id = room.user2_id if room.user1_id == user.id else room.user1_id
        if other_id is None:
            continue
        count = int(private_room_unread_map.get(room.id, 0))
        if count > 0:
            private_counts[str(other_id)] = count

    group_room_ids = [membership.room_id for membership in group_memberships]
    group_threshold_map = {}
    for membership in group_memberships:
        threshold = membership.last_seen_at or membership.joined_at
        clear_at = clear_map.get(membership.room_id)
        if clear_at and (threshold is None or clear_at > threshold):
            threshold = clear_at
        if threshold:
            group_threshold_map[membership.room_id] = threshold

    group_room_unread_map = _aggregate_unread_counts_by_room(
        group_room_ids,
        group_threshold_map,
        sender_id=user.id,
        require_unseen=False,
    )
    for membership in group_memberships:
        count = int(group_room_unread_map.get(membership.room_id, 0))
        if count > 0:
            group_counts[membership.room.room_key] = count

    personal_total = sum(private_counts.values())
    groups_total = sum(group_counts.values())
    filter_totals = {
        "all": personal_total + groups_total,
        "personal": personal_total,
        "groups": groups_total,
    }
    return private_counts, group_counts, filter_totals["all"], filter_totals


def _can_manage_group(user, room):
    if user.is_superuser:
        return True
    if room.created_by_id == user.id:
        return True
    return ChatRoomMember.objects.filter(room=room, user=user, is_admin=True).exists()


def _user_can_access_room(user, room):
    if room.room_type == "group":
        return ChatRoomMember.objects.filter(room=room, user=user).exists()
    if room.room_type == "private":
        return user.id in {room.user1_id, room.user2_id}
    return False


def _user_can_pin_messages(user, room):
    if not _user_can_access_room(user, room):
        return False
    if room.room_type == "group":
        return _can_manage_group(user, room)
    return True


def _get_user_pinned_chat_map(user):
    return {
        row["room_id"]: row["pinned_at"]
        for row in PinnedChat.objects.filter(user=user).values("room_id", "pinned_at")
    }


def _get_room_message(room, message_ref):
    try:
        message_ref = int(message_ref)
    except (TypeError, ValueError):
        return None
    return (
        ChatMessage.objects.filter(room=room)
        .filter(Q(redis_id=message_ref) | Q(id=message_ref))
        .select_related("sender")
        .order_by("-id")
        .first()
    )


def _message_pin_preview(message):
    if message.is_deleted:
        return "Deleted message"
    if message.message:
        return message.message[:120]
    return "Attachment"


def _serialize_pinned_message(pin):
    return {
        "room_key": pin.room.room_key,
        "message_id": _stable_message_id(pin.message),
        "pinned_at": timezone.localtime(pin.pinned_at).isoformat(),
        "pinned_by_id": pin.pinned_by_id,
        "preview": _message_pin_preview(pin.message),
    }


def get_direct_chat_items(
    user,
    selected_filter,
    private_unread_counts,
    pinned_chat_map=None,
    private_rooms=None,
    clear_map=None,
):
    pinned_chat_map = pinned_chat_map or {}
    all_users = list(Employee.objects.filter(is_active=True).order_by("first_name", "last_name", "id"))
    side_users = [emp for emp in all_users if emp.id != user.id]

    if private_rooms is None:
        private_rooms = list(
            ChatRoom.objects.filter(room_type="private")
            .filter(Q(user1_id=user.id) | Q(user2_id=user.id))
            .only("id", "room_key", "user1_id", "user2_id")
        )
    else:
        private_rooms = list(private_rooms)

    private_room_ids = [room.id for room in private_rooms]
    if clear_map is None:
        clear_map = _get_user_clear_map(user, private_room_ids)
    private_threshold_map = {
        room_id: clear_map.get(room_id)
        for room_id in private_room_ids
        if clear_map.get(room_id)
    }
    last_message_map = _get_last_visible_message_rows(private_room_ids, private_threshold_map)

    room_by_target = {}
    for room in private_rooms:
        target_id = room.user2_id if room.user1_id == user.id else room.user1_id
        if target_id is None:
            continue
        room_by_target[target_id] = room

    presence_map = get_presence_snapshot([emp.id for emp in all_users])

    direct_chats = []
    for emp in all_users:
        room = room_by_target.get(emp.id)
        room_key = room.room_key if room else _build_private_room_key(user.id, emp.id)
        last_message = last_message_map.get(room.id) if room else None
        pinned_at = pinned_chat_map.get(room.id) if room else None
        presence = presence_map.get(str(emp.id), _presence_default())
        is_self = emp.id == user.id
        if is_self:
            presence = {"status": "online", "last_seen": None}

        direct_chats.append(
            {
                "employee": emp,
                "display_name": "Saved Messages" if is_self else _display_name(emp),
                "chat_url": _with_filter(
                    reverse("private_chat", kwargs={"user_id": emp.id}),
                    selected_filter,
                ),
                "room_key": room_key,
                "avatar_url": _avatar_url(emp),
                "is_self": is_self,
                "last_message_at": last_message.get("created_at") if last_message else None,
                "last_message_preview": _message_preview(last_message),
                "unread_count": 0 if is_self else int(private_unread_counts.get(str(emp.id), 0)),
                "presence_status": presence.get("status", "offline"),
                "presence_last_seen": presence.get("last_seen"),
                "is_pinned": bool(pinned_at),
                "pinned_at": pinned_at,
            }
        )

    direct_chats.sort(
        key=lambda entry: (
            0 if entry["is_pinned"] else 1,
            -(entry["pinned_at"].timestamp() if entry["pinned_at"] else 0),
            entry["last_message_at"] is None,
            -(entry["last_message_at"].timestamp() if entry["last_message_at"] else 0),
            entry["display_name"].lower(),
        )
    )
    return side_users, direct_chats, presence_map


def get_group_chat_items(
    user,
    selected_filter,
    group_unread_counts,
    pinned_chat_map=None,
    memberships=None,
    clear_map=None,
):
    pinned_chat_map = pinned_chat_map or {}
    if memberships is None:
        memberships = list(
            ChatRoomMember.objects.filter(user=user, room__room_type="group")
            .select_related("room")
        )
    else:
        memberships = list(memberships)

    group_room_ids = [membership.room_id for membership in memberships]
    if clear_map is None:
        clear_map = _get_user_clear_map(user, group_room_ids)
    group_threshold_map = {}
    for membership in memberships:
        threshold = membership.last_seen_at or membership.joined_at
        clear_at = clear_map.get(membership.room_id)
        if clear_at and (threshold is None or clear_at > threshold):
            threshold = clear_at
        if threshold:
            group_threshold_map[membership.room_id] = threshold
    last_message_map = _get_last_visible_message_rows(group_room_ids, group_threshold_map)

    group_items = []
    for membership in memberships:
        room = membership.room
        last_message = last_message_map.get(room.id)
        pinned_at = pinned_chat_map.get(room.id)
        group_items.append(
            {
                "room": room,
                "room_key": room.room_key,
                "name": room.name or room.room_key,
                "icon_url": _group_icon_url(room),
                "chat_url": _with_filter(
                    reverse("group_chat_room", kwargs={"room_key": room.room_key}),
                    selected_filter,
                ),
                "last_message_at": last_message.get("created_at") if last_message else None,
                "last_message_preview": _message_preview(last_message),
                "unread_count": int(group_unread_counts.get(room.room_key, 0)),
                "is_creator": room.created_by_id == user.id,
                "is_pinned": bool(pinned_at),
                "pinned_at": pinned_at,
            }
        )

    group_items.sort(
        key=lambda entry: (
            0 if entry["is_pinned"] else 1,
            -(entry["pinned_at"].timestamp() if entry["pinned_at"] else 0),
            entry["last_message_at"] is None,
            -(entry["last_message_at"].timestamp() if entry["last_message_at"] else 0),
            entry["name"].lower(),
        )
    )
    return group_items


def get_forward_destinations(direct_chats, groups):
    destinations = []

    for grp in groups:
        destinations.append(
            {
                "key": f"group:{grp['room_key']}",
                "type": "group",
                "room_key": grp["room_key"],
                "name": grp["name"],
            }
        )

    for entry in direct_chats:
        emp = entry["employee"]
        destinations.append(
            {
                "key": f"private:{emp.id}",
                "type": "private",
                "target_id": emp.id,
                "name": entry["display_name"],
            }
        )

    return destinations

def _is_partial_request(request):
    header_flag = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    partial_flag = (request.headers.get("X-Chat-Partial", "") or "").lower() in {"1", "true", "yes"}
    return header_flag or partial_flag


def _build_chat_config(request, context):
    message_info_template = reverse("chat_message_info", kwargs={"message_ref": 0})
    return {
        "chat_type": context.get("chat_type") or "home",
        "current_user_id": request.user.id,
        "chat_target_id": context.get("chat_user").id if context.get("chat_user") else "",
        "room_key": context.get("room_key") or "",
        "room_name": context.get("room_name") or "",
        "selected_filter": context.get("selected_filter") or "",
        "group_member_ids": context.get("group_member_ids") or [],
        "forward_destinations": context.get("forward_destinations") or [],
        "initial_private_unread_counts": context.get("private_unread_counts") or {},
        "initial_group_unread_counts": context.get("group_unread_counts") or {},
        "initial_filter_unread_counts": context.get("filter_unread_counts") or {},
        "presence_snapshot": context.get("presence_map") or {},
        "chat_user_presence": context.get("chat_user_presence") or _presence_default(),
        "can_manage_group": bool(context.get("can_manage_group")),
        "can_pin_messages": bool(context.get("can_pin_messages")),
        "is_chat_pinned": bool(context.get("is_chat_pinned")),
        "urls": {
            "upload_url": reverse("upload_chat_file"),
            "create_group_url": reverse("create_group"),
            "add_group_members_url": reverse("add_group_members"),
            "message_info_url_template": message_info_template,
            "unread_counts_url": reverse("chat_unread_counts"),
            "forward_message_url": reverse("forward_chat_message"),
            "edit_group_name_url": reverse("edit_group_name"),
            "edit_group_icon_url": reverse("edit_group_icon"),
            "remove_group_member_url": reverse("remove_group_member"),
            "leave_group_url": reverse("leave_group"),
            "clear_chat_url": reverse("clear_chat_for_me"),
            "presence_snapshot_url": reverse("chat_presence_snapshot"),
            "chat_home_url": reverse("chat_home"),
            "pin_chat_url": reverse("pin_chat"),
            "unpin_chat_url": reverse("unpin_chat"),
            "pin_message_url": reverse("pin_message"),
            "unpin_message_url": reverse("unpin_message"),
        },
    }


def _render_chat_response(request, context):
    context["chat_config"] = _build_chat_config(request, context)
    if not _is_partial_request(request):
        return render(request, "group_chat.html", context)

    sidebar_html = render_to_string(
        "employee_chat/partials/chat_sidebar.html",
        context=context,
        request=request,
    )
    panel_html = render_to_string(
        "employee_chat/partials/chat_panel.html",
        context=context,
        request=request,
    )
    return JsonResponse(
        {
            "sidebar_html": sidebar_html,
            "panel_html": panel_html,
            "chat_config": context["chat_config"],
            "request_path": request.get_full_path(),
        }
    )


def _build_page_context(
    request,
    *,
    room=None,
    chat_type="home",
    chat_user=None,
    room_name="",
    no_chat=False,
):
    selected_filter = _normalize_filter(request.GET.get("filter"))
    pinned_chat_map = _get_user_pinned_chat_map(request.user)
    private_rooms = list(
        ChatRoom.objects.filter(room_type="private")
        .filter(Q(user1_id=request.user.id) | Q(user2_id=request.user.id))
        .only("id", "room_key", "user1_id", "user2_id")
    )
    group_memberships = list(
        ChatRoomMember.objects.filter(user=request.user, room__room_type="group")
        .select_related("room")
    )
    all_room_ids = list({room.id for room in private_rooms} | {membership.room_id for membership in group_memberships})
    clear_map = _get_user_clear_map(request.user, all_room_ids)

    # Performance optimization: reuse preloaded room/membership/clear maps across unread and sidebar builders.
    private_unread_counts, group_unread_counts, total_chat_unread, filter_unread_counts = get_chat_unread_counts(
        request.user,
        private_rooms=private_rooms,
        group_memberships=group_memberships,
        clear_map=clear_map,
    )

    employees, direct_chats, presence_map = get_direct_chat_items(
        request.user,
        selected_filter=selected_filter,
        private_unread_counts=private_unread_counts,
        pinned_chat_map=pinned_chat_map,
        private_rooms=private_rooms,
        clear_map=clear_map,
    )
    group_items = get_group_chat_items(
        request.user,
        selected_filter=selected_filter,
        group_unread_counts=group_unread_counts,
        pinned_chat_map=pinned_chat_map,
        memberships=group_memberships,
        clear_map=clear_map,
    )
    forward_destinations = get_forward_destinations(direct_chats, group_items)

    messages = []
    pinned_messages = []
    pinned_message_ids = []
    group_members_info = []
    group_member_ids = []
    can_manage_group = False
    can_pin_messages = False
    is_chat_pinned = bool(room and pinned_chat_map.get(room.id))
    chat_user_presence = _presence_default()
    active_group_icon_url = ""

    if room and not no_chat:
        messages_qs = _visible_room_messages(room, request.user).order_by("-id")[:50]
        messages = list(reversed(messages_qs))
        can_pin_messages = _user_can_pin_messages(request.user, room)

        pinned_qs = (
            PinnedMessage.objects.filter(room=room, message__is_deleted=False)
            .select_related("message", "message__sender", "pinned_by")
            .order_by("-pinned_at", "-id")
        )
        pin_limit = _message_pin_limit(room)
        if pin_limit is not None:
            pinned_qs = pinned_qs[:pin_limit]
        pinned_messages = list(pinned_qs)
        pinned_message_ids = [_stable_message_id(pin.message) for pin in pinned_messages]

    if chat_type == "private" and chat_user:
        if chat_user.id == request.user.id:
            chat_user_presence = {"status": "online", "last_seen": None}
        else:
            chat_user_presence = presence_map.get(str(chat_user.id), _presence_default())

    if chat_type == "group" and room:
        can_manage_group = _can_manage_group(request.user, room)
        active_group_icon_url = _group_icon_url(room)
        memberships = (
            ChatRoomMember.objects.filter(room=room)
            .select_related("user")
            .order_by("-is_admin", "user__first_name", "user__last_name")
        )
        for membership in memberships:
            user_obj = membership.user
            is_creator = room.created_by_id == user_obj.id
            role_label = "Creator" if is_creator else ("Admin" if membership.is_admin else "Member")
            group_member_ids.append(user_obj.id)
            group_members_info.append(
                {
                    "user": user_obj,
                    "avatar_url": _avatar_url(user_obj),
                    "display_name": _display_name(user_obj),
                    "is_creator": is_creator,
                    "is_admin": bool(membership.is_admin),
                    "role_label": role_label,
                    "can_remove": bool(can_manage_group and not is_creator),
                }
            )

    context = {
        "employees": employees,
        "direct_chats": direct_chats,
        "groups": group_items,
        "messages": messages,
        "pinned_messages": pinned_messages,
        "pinned_message_ids": pinned_message_ids,
        "chat_user": chat_user,
        "chat_type": chat_type,
        "room_key": room.room_key if room else "",
        "room_name": room_name,
        "no_chat": no_chat,
        "selected_filter": selected_filter,
        "group_member_ids": group_member_ids,
        "group_members_info": group_members_info,
        "can_manage_group": can_manage_group,
        "can_pin_messages": can_pin_messages,
        "is_chat_pinned": is_chat_pinned,
        "forward_destinations": forward_destinations,
        "private_unread_counts": private_unread_counts,
        "group_unread_counts": group_unread_counts,
        "total_chat_unread": total_chat_unread,
        "filter_unread_counts": filter_unread_counts,
        "presence_map": presence_map,
        "chat_user_presence": chat_user_presence,
        "active_group_icon_url": active_group_icon_url,
    }
    return context


def _mark_private_chat_seen(user, room):
    now = timezone.now()
    (
        ChatMessage.objects.filter(room=room, is_deleted=False, is_seen=False)
        .exclude(sender_id=user.id)
        .update(
            is_seen=True,
            seen_at=now,
            is_delivered=True,
            delivered_at=now,
        )
    )


def _broadcast_room_pin_event(room, event_type, data):
    channel_layer = get_channel_layer()
    if not channel_layer:
        return
    async_to_sync(channel_layer.group_send)(
        f"chat_{room.room_key}",
        {
            "type": event_type,
            "data": data,
        },
    )


@login_required
@require_POST
def pin_chat(request):
    room_key = request.POST.get("room_key", "").strip()
    if not room_key:
        return JsonResponse({"error": "room_key is required"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key)
    if not _user_can_access_room(request.user, room):
        return HttpResponseForbidden("Not allowed")

    auto_unpinned_room_key = ""
    already_pinned = False

    with transaction.atomic():
        existing = PinnedChat.objects.filter(room=room, user=request.user).first()
        if existing:
            already_pinned = True
        else:
            oldest_pins = list(
                PinnedChat.objects.select_for_update()
                .select_related("room")
                .filter(user=request.user)
                .order_by("pinned_at", "id")[:MAX_PINNED_CHATS_PER_USER]
            )
            if len(oldest_pins) >= MAX_PINNED_CHATS_PER_USER:
                oldest = oldest_pins[0]
                auto_unpinned_room_key = oldest.room.room_key
                oldest.delete()
            PinnedChat.objects.get_or_create(room=room, user=request.user)

    return JsonResponse(
        {
            "success": True,
            "room_key": room.room_key,
            "already_pinned": already_pinned,
            "auto_unpinned_room_key": auto_unpinned_room_key,
            "is_pinned": True,
        }
    )


@login_required
@require_POST
def unpin_chat(request):
    room_key = request.POST.get("room_key", "").strip()
    if not room_key:
        return JsonResponse({"error": "room_key is required"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key)
    if not _user_can_access_room(request.user, room):
        return HttpResponseForbidden("Not allowed")

    deleted, _ = PinnedChat.objects.filter(room=room, user=request.user).delete()
    return JsonResponse(
        {
            "success": True,
            "room_key": room.room_key,
            "is_pinned": False,
            "was_pinned": bool(deleted),
        }
    )


@login_required
@require_POST
def pin_message(request):
    room_key = request.POST.get("room_key", "").strip()
    message_ref = request.POST.get("message_id", "").strip()
    if not room_key or not message_ref:
        return JsonResponse({"error": "room_key and message_id are required"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key)
    if not _user_can_access_room(request.user, room):
        return HttpResponseForbidden("Not allowed")
    if not _user_can_pin_messages(request.user, room):
        return HttpResponseForbidden("Not allowed")

    msg = _get_room_message(room, message_ref)
    if not msg or msg.is_deleted:
        return JsonResponse({"error": "Message not found"}, status=404)

    auto_unpinned_ids = []
    created = False

    with transaction.atomic():
        existing = (
            PinnedMessage.objects.select_related("message", "room", "pinned_by")
            .filter(room=room, message=msg)
            .first()
        )
        if existing:
            pin_row = existing
        else:
            pin_limit = _message_pin_limit(room)
            if pin_limit is not None:
                oldest_rows = list(
                    PinnedMessage.objects.select_for_update()
                    .select_related("message")
                    .filter(room=room)
                    .order_by("pinned_at", "id")
                )
                while len(oldest_rows) >= pin_limit:
                    oldest = oldest_rows.pop(0)
                    auto_unpinned_ids.append(_stable_message_id(oldest.message))
                    oldest.delete()

            pin_row, created = PinnedMessage.objects.get_or_create(
                room=room,
                message=msg,
                defaults={"pinned_by": request.user},
            )
        # Permanent retention protection (always ensure)
        ChatMessage.objects.filter(id=msg.id).update(was_ever_pinned=True)  

    for removed_id in auto_unpinned_ids:
        _broadcast_room_pin_event(
            room,
            "unpin_message_event",
            {
                "room_key": room.room_key,
                "message_id": removed_id,
            },
        )

    if created:
        _broadcast_room_pin_event(
            room,
            "pin_message_event",
            _serialize_pinned_message(pin_row),
        )

    return JsonResponse(
        {
            "success": True,
            "created": created,
            "pin": _serialize_pinned_message(pin_row),
            "auto_unpinned_ids": auto_unpinned_ids,
        }
    )


@login_required
@require_POST
def unpin_message(request):
    room_key = request.POST.get("room_key", "").strip()
    message_ref = request.POST.get("message_id", "").strip()
    if not room_key or not message_ref:
        return JsonResponse({"error": "room_key and message_id are required"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key)
    if not _user_can_access_room(request.user, room):
        return HttpResponseForbidden("Not allowed")
    if not _user_can_pin_messages(request.user, room):
        return HttpResponseForbidden("Not allowed")

    try:
        message_ref_int = int(message_ref)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid message_id"}, status=400)

    pin_row = (
        PinnedMessage.objects.select_related("message")
        .filter(room=room)
        .filter(Q(message__redis_id=message_ref_int) | Q(message_id=message_ref_int))
        .order_by("-id")
        .first()
    )
    if not pin_row:
        return JsonResponse({"success": True, "room_key": room.room_key, "was_pinned": False})

    message_id = _stable_message_id(pin_row.message)
    pin_row.delete()

    _broadcast_room_pin_event(
        room,
        "unpin_message_event",
        {
            "room_key": room.room_key,
            "message_id": message_id,
        },
    )

    return JsonResponse(
        {
            "success": True,
            "room_key": room.room_key,
            "message_id": message_id,
            "was_pinned": True,
        }
    )

# ==========================================
# CREATE GROUP
# ==========================================
@login_required
@require_POST
def create_group(request):
    group_name = request.POST.get("name", "").strip()
    member_ids = request.POST.getlist("members[]")
    icon_file = request.FILES.get("icon")

    if not group_name:
        return JsonResponse({"error": "Group name required"}, status=400)
    if icon_file and not str(getattr(icon_file, "content_type", "")).lower().startswith("image/"):
        return JsonResponse({"error": "Group icon must be an image file"}, status=400)

    room_key = f"group_{request.user.id}_{int(timezone.now().timestamp())}"
    room = ChatRoom.objects.create(
        room_key=room_key,
        room_type="group",
        name=group_name,
        icon=icon_file,
        created_by=request.user,
    )
    ChatRoomMember.objects.get_or_create(room=room, user=request.user, defaults={"is_admin": True})
    ChatRoomMember.objects.filter(room=room, user=request.user).update(is_admin=True)

    for raw_member_id in member_ids:
        try:
            member_id = int(raw_member_id)
        except (TypeError, ValueError):
            continue
        if member_id == request.user.id:
            continue
        employee = Employee.objects.filter(id=member_id).first()
        if not employee:
            continue
        ChatRoomMember.objects.get_or_create(room=room, user=employee, defaults={"is_admin": False})

    return JsonResponse(
        {
            "success": True,
            "room_key": room.room_key,
            "room_name": room.name,
            "icon_url": _group_icon_url(room),
        }
    )


@login_required
@require_POST
def add_group_members(request):
    room_key = request.POST.get("room_key", "").strip()
    member_ids = request.POST.getlist("members[]")

    if not room_key:
        return JsonResponse({"error": "Missing room_key"}, status=400)
    if not member_ids:
        return JsonResponse({"error": "Select at least one member"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key, room_type="group")
    if not _can_manage_group(request.user, room):
        return HttpResponseForbidden("Only creator/admin can add members")

    existing_member_ids = set(ChatRoomMember.objects.filter(room=room).values_list("user_id", flat=True))
    added_members = []
    for raw_id in member_ids:
        try:
            member_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if member_id in existing_member_ids:
            continue
        employee = Employee.objects.filter(id=member_id).first()
        if not employee:
            continue
        ChatRoomMember.objects.create(room=room, user=employee, is_admin=False)
        existing_member_ids.add(member_id)
        added_members.append(
            {
                "id": employee.id,
                "name": _display_name(employee),
                "image_url": _avatar_url(employee),
                "role_label": "Member",
            }
        )

    if not added_members:
        return JsonResponse({"error": "No new members were added"}, status=400)

    channel_layer = get_channel_layer()
    if channel_layer:
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.room_key}",
            {
                "type": "members_added_event",
                "data": {
                    "room_key": room.room_key,
                    "added_members": added_members,
                    "total_members": len(existing_member_ids),
                },
            },
        )

    return JsonResponse(
        {
            "success": True,
            "added_members": added_members,
            "total_members": len(existing_member_ids),
        }
    )


@login_required
@require_POST
def edit_group_name(request):
    room_key = request.POST.get("room_key", "").strip()
    new_name = request.POST.get("name", "").strip()

    if not room_key or not new_name:
        return JsonResponse({"error": "room_key and name are required"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key, room_type="group")
    if not _can_manage_group(request.user, room):
        return HttpResponseForbidden("Only creator/admin can edit group name")

    room.name = new_name
    room.save(update_fields=["name"])

    channel_layer = get_channel_layer()
    if channel_layer:
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.room_key}",
            {
                "type": "group_updated_event",
                "data": {
                    "room_key": room.room_key,
                    "name": room.name,
                    "icon_url": _group_icon_url(room),
                },
            },
        )

    return JsonResponse(
        {
            "success": True,
            "room_key": room.room_key,
            "name": room.name,
            "icon_url": _group_icon_url(room),
        }
    )


@login_required
@require_POST
def edit_group_icon(request):
    room_key = request.POST.get("room_key", "").strip()
    icon_file = request.FILES.get("icon")

    if not room_key:
        return JsonResponse({"error": "room_key is required"}, status=400)
    if not icon_file:
        return JsonResponse({"error": "Select an icon image"}, status=400)
    if not str(getattr(icon_file, "content_type", "")).lower().startswith("image/"):
        return JsonResponse({"error": "Group icon must be an image file"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key, room_type="group")
    if not _can_manage_group(request.user, room):
        return HttpResponseForbidden("Only creator/admin can change group icon")

    room.icon = icon_file
    room.save(update_fields=["icon"])

    payload = {
        "room_key": room.room_key,
        "name": room.name or room.room_key,
        "icon_url": _group_icon_url(room),
    }

    channel_layer = get_channel_layer()
    if channel_layer:
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.room_key}",
            {
                "type": "group_updated_event",
                "data": payload,
            },
        )

    return JsonResponse({"success": True, **payload})


@login_required
@require_POST
def remove_group_member(request):
    room_key = request.POST.get("room_key", "").strip()
    member_id = request.POST.get("member_id", "").strip()

    if not room_key or not member_id:
        return JsonResponse({"error": "room_key and member_id are required"}, status=400)
    try:
        member_id = int(member_id)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid member_id"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key, room_type="group")
    if not _can_manage_group(request.user, room):
        return HttpResponseForbidden("Only creator/admin can remove members")

    if room.created_by_id == member_id:
        return JsonResponse({"error": "Group creator cannot be removed"}, status=400)

    membership = ChatRoomMember.objects.filter(room=room, user_id=member_id).first()
    if not membership:
        return JsonResponse({"error": "Member not found in group"}, status=404)
    membership.delete()

    total_members = ChatRoomMember.objects.filter(room=room).count()

    channel_layer = get_channel_layer()
    if channel_layer:
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.room_key}",
            {
                "type": "member_removed_event",
                "data": {
                    "room_key": room.room_key,
                    "member_id": member_id,
                    "total_members": total_members,
                },
            },
        )

    return JsonResponse(
        {
            "success": True,
            "room_key": room.room_key,
            "member_id": member_id,
            "total_members": total_members,
        }
    )


@login_required
@require_POST
def leave_group(request):
    room_key = request.POST.get("room_key", "").strip()
    if not room_key:
        return JsonResponse({"error": "room_key is required"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key, room_type="group")
    membership = ChatRoomMember.objects.filter(room=room, user=request.user).first()
    if not membership:
        return JsonResponse({"error": "You are not a member of this group"}, status=400)

    membership.delete()
    remaining_members = ChatRoomMember.objects.filter(room=room).select_related("user").order_by("-is_admin", "joined_at")
    room_deleted = False

    if not remaining_members.exists():
        room.delete()
        room_deleted = True
    elif room.created_by_id == request.user.id:
        next_owner = remaining_members.first()
        room.created_by = next_owner.user
        room.save(update_fields=["created_by"])
        if not next_owner.is_admin:
            next_owner.is_admin = True
            next_owner.save(update_fields=["is_admin"])

    channel_layer = get_channel_layer()
    if channel_layer and not room_deleted:
        async_to_sync(channel_layer.group_send)(
            f"chat_{room.room_key}",
            {
                "type": "member_left_event",
                "data": {
                    "room_key": room.room_key,
                    "member_id": request.user.id,
                    "total_members": ChatRoomMember.objects.filter(room=room).count(),
                },
            },
        )

    return JsonResponse(
        {
            "success": True,
            "room_deleted": room_deleted,
            "redirect_url": _with_filter(reverse("chat_home"), _normalize_filter(request.GET.get("filter"))),
        }
    )


@login_required
@require_POST
def clear_chat_for_me(request):
    room_key = request.POST.get("room_key", "").strip()
    if not room_key:
        return JsonResponse({"error": "room_key is required"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key)
    if not _user_can_access_room(request.user, room):
        return HttpResponseForbidden("Not allowed")

    clear_row, _ = ChatClearHistory.objects.update_or_create(
        room=room,
        user=request.user,
        defaults={"cleared_at": timezone.now()},
    )
    if room.room_type == "group":
        ChatRoomMember.objects.filter(room=room, user=request.user).update(last_seen_at=clear_row.cleared_at)

    return JsonResponse(
        {
            "success": True,
            "room_key": room.room_key,
            "cleared_at": timezone.localtime(clear_row.cleared_at).isoformat(),
        }
    )

# ==========================================
# OPEN GROUP CHAT
# ==========================================
@login_required
def group_chat(request, room_key):
    room = get_object_or_404(ChatRoom, room_key=room_key)
    if not _user_can_access_room(request.user, room):
        return HttpResponseForbidden("Not allowed")

    chat_user = None
    chat_type = room.room_type
    room_name = room.name or room.room_key

    if room.room_type == "group":
        ChatRoomMember.objects.filter(room=room, user=request.user).update(last_seen_at=timezone.now())
        chat_type = "group"
    else:
        other_id = room.user2_id if request.user.id == room.user1_id else room.user1_id
        chat_user = get_object_or_404(Employee, id=other_id)
        room_name = "Saved Messages" if chat_user.id == request.user.id else _display_name(chat_user)
        chat_type = "private"
        _mark_private_chat_seen(request.user, room)

    context = _build_page_context(
        request,
        room=room,
        chat_type=chat_type,
        chat_user=chat_user,
        room_name=room_name,
        no_chat=False,
    )
    return _render_chat_response(request, context)


# ==========================================
# PRIVATE CHAT
# ==========================================
@login_required
def private_chat(request, user_id):
    other = get_object_or_404(Employee, id=user_id)
    room_key = _build_private_room_key(request.user.id, other.id)

    small, large = sorted([request.user.id, other.id])
    room, _ = ChatRoom.objects.get_or_create(
        room_key=room_key,
        defaults={
            "room_type": "private",
            "user1_id": small,
            "user2_id": large,
        },
    )

    if room.room_type != "private":
        return HttpResponseForbidden("Invalid chat type")
    if request.user.id not in {room.user1_id, room.user2_id}:
        return HttpResponseForbidden("Not allowed")

    _mark_private_chat_seen(request.user, room)
    room_name = "Saved Messages" if other.id == request.user.id else _display_name(other)

    context = _build_page_context(
        request,
        room=room,
        chat_type="private",
        chat_user=other,
        room_name=room_name,
        no_chat=False,
    )
    return _render_chat_response(request, context)


# ==========================================
# EDIT MESSAGE
# ==========================================
@login_required
def edit_message(request, message_id):
    msg = get_object_or_404(ChatMessage, id=message_id, is_deleted=False)

    if msg.sender_id != request.user.id and not request.user.is_superuser:
        return HttpResponseForbidden("You cannot edit this message")

    if request.method == "POST":
        raw_text = request.POST.get("message", "")
        msg_type = getattr(msg, "message_type", "text") or "text"
        new_text = raw_text if msg_type == "code" else raw_text.strip()
        if new_text:
            msg.message = new_text
            msg.is_edited = True
            msg.edited_at = timezone.now()
            msg.save(update_fields=["message", "is_edited", "edited_at"])

    return JsonResponse({"success": True})


# ==========================================
# DELETE MESSAGE (SOFT DELETE)
# ==========================================
@login_required
def delete_message(request, message_id):
    msg = get_object_or_404(ChatMessage, id=message_id, is_deleted=False)

    if msg.sender_id != request.user.id and not request.user.is_superuser:
        return HttpResponseForbidden("You cannot delete this message")

    msg.is_deleted = True
    msg.deleted_at = timezone.now()
    msg.save(update_fields=["is_deleted", "deleted_at"])
    PinnedMessage.objects.filter(message=msg).delete()

    return JsonResponse({"success": True})


@login_required
def chat_message_info(request, message_ref):
    msg = (
        ChatMessage.objects.filter(Q(redis_id=message_ref) | Q(id=message_ref))
        .select_related("room", "sender")
        .order_by("-id")
        .first()
    )
    if not msg:
        return JsonResponse({"error": "Message not found"}, status=404)

    if not _user_can_access_room(request.user, msg.room):
        return HttpResponseForbidden("Not allowed")

    return JsonResponse(
        {
            "id": msg.redis_id if msg.redis_id else msg.id,
            "room_type": msg.room.room_type,
            "is_me": msg.sender_id == request.user.id,
            "sender_name": _display_name(msg.sender),
            "created_at": timezone.localtime(msg.created_at).isoformat(),
            "is_delivered": bool(getattr(msg, "is_delivered", False)),
            "delivered_at": timezone.localtime(msg.delivered_at).isoformat() if msg.delivered_at else None,
            "is_seen": bool(getattr(msg, "is_seen", False)),
            "seen_at": timezone.localtime(msg.seen_at).isoformat() if msg.seen_at else None,
            # ADDED FIELDS:
            "message": msg.message if not msg.is_deleted else "",
            "message_type": getattr(msg, "message_type", "text"),
            "is_deleted": msg.is_deleted,
        }
    )
@login_required
def chat_unread_counts(request):
    private_counts, group_counts, total_unread, filter_totals = get_chat_unread_counts(request.user)
    return JsonResponse(
        {
            "private": private_counts,
            "group": group_counts,
            "total_unread": total_unread,
            "filters": filter_totals,
        }
    )


@login_required
def chat_presence_snapshot(request):
    ids_raw = request.GET.get("ids", "")
    user_ids = []
    for token in ids_raw.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            user_ids.append(int(token))
        except (TypeError, ValueError):
            continue

    if not user_ids:
        user_ids = list(Employee.objects.filter(is_active=True).values_list("id", flat=True))

    return JsonResponse({"presence": get_presence_snapshot(user_ids)})


@login_required
@require_POST
def forward_chat_message(request):
    try:
        payload = json.loads((request.body or b"{}").decode("utf-8"))
    except Exception:
        return JsonResponse({"error": "Invalid request payload"}, status=400)

    message_text = payload.get("message") or ""
    message_type = (payload.get("message_type") or "text").strip().lower()
    if message_type not in {"text", "code", "file"}:
        message_type = "text"
    destinations = payload.get("destinations") or []

    if not message_text:
        return JsonResponse({"error": "Message text is required"}, status=400)

    # Only strip text messages, preserve code messages exactly
    message_to_save = message_text if message_type == "code" else message_text.strip()
    if not message_to_save:
        return JsonResponse({"error": "Message text is required"}, status=400)

    # Validate length based on message type
    if message_type == "code":
        max_len = getattr(settings, "CHAT_MESSAGE_MAX_LENGTH", 15000)
    else:
        max_len = getattr(settings, "CHAT_MESSAGE_MAX_LENGTH", 5000)

    if len(message_to_save) > max_len:
        return JsonResponse({"error": "Message too long"}, status=400)

    if not isinstance(destinations, list) or not destinations:
        return JsonResponse({"error": "Select at least one destination"}, status=400)

    resolved_rooms = {}
    for entry in destinations:
        if not isinstance(entry, dict):
            continue
        entry_type = (entry.get("type") or "").strip().lower()

        if entry_type == "group":
            room_key = (entry.get("room_key") or "").strip()
            if not room_key:
                continue
            room = ChatRoom.objects.filter(room_key=room_key, room_type="group").first()
            if not room:
                continue
            if not ChatRoomMember.objects.filter(room=room, user=request.user).exists():
                continue
            resolved_rooms[room.room_key] = room
            continue

        if entry_type == "private":
            try:
                target_user_id = int(entry.get("target_id"))
            except (TypeError, ValueError):
                continue

            target_user = Employee.objects.filter(id=target_user_id).first()
            if not target_user:
                continue

            room_key = _build_private_room_key(request.user.id, target_user_id)
            small, large = sorted([request.user.id, target_user_id])
            room, _ = ChatRoom.objects.get_or_create(
                room_key=room_key,
                defaults={
                    "room_type": "private",
                    "user1_id": small,
                    "user2_id": large,
                },
            )
            if room.room_type != "private":
                continue
            if request.user.id not in {room.user1_id, room.user2_id}:
                continue
            resolved_rooms[room.room_key] = room

    rooms = list(resolved_rooms.values())
    if not rooms:
        return JsonResponse({"error": "No valid destinations found"}, status=400)

    redis_client = _get_redis_client()
    if not redis_client:
        return JsonResponse({"error": "Forward service unavailable"}, status=503)

    current = redis_client.get(CHAT_ID_COUNTER)
    if current is None:
        max_db = ChatMessage.objects.aggregate(Max("redis_id"))["redis_id__max"] or 0
        redis_client.set(CHAT_ID_COUNTER, max_db)

    channel_layer = get_channel_layer()
    forwarded_count = 0
    sender_name = _display_name(request.user)

    for room in rooms:
        redis_id = int(redis_client.incr(CHAT_ID_COUNTER))
        created_at = timezone.now()

        ChatMessage.objects.create(
            room=room,
            sender=request.user,
            message=message_to_save,
            message_type=message_type,
            redis_id=redis_id,
            is_forwarded=True,
            created_at=created_at,
        )

        insert_payload = {
            "id": redis_id,
            "room_key": room.room_key,
            "sender_id": request.user.id,
            "message": message_to_save,
            "message_type": message_type,
            "reply_to_id": None,
            "is_forwarded": True,
            "created_at": created_at.isoformat(),
        }
        try:
            redis_client.rpush(CHAT_INSERT_QUEUE, json.dumps(insert_payload))
        except Exception:
            pass

        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                f"chat_{room.room_key}",
                {
                    "type": "chat_send",
                    "data": {
                        "id": redis_id,
                        "sender": sender_name,
                        "sender_id": request.user.id,
                        "message": message_to_save,
                        "message_type": message_type,
                        "reply": None,
                        "is_forwarded": True,
                        "created_at": created_at.isoformat(),
                        "edited": False,
                        "is_deleted": False,
                        "time": timezone.localtime(created_at).strftime("%H:%M"),
                    },
                },
            )

        forwarded_count += 1

    return JsonResponse(
        {
            "success": True,
            "forwarded_count": forwarded_count,
            "total_requested": len(destinations),
        }
    )

# ==========================================
# UPLOAD FILE (CHAT ATTACHMENT)
# ==========================================
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

@login_required
def upload_chat_file(request):
    file = request.FILES.get("file")
    room_key = request.POST.get("room_key")
    caption = (request.POST.get("caption") or request.POST.get("message") or "").strip()

    if not file:
        return JsonResponse({"error": "No file uploaded"}, status=400)
    if not room_key:
        return JsonResponse({"error": "Missing room_key"}, status=400)

    room = get_object_or_404(ChatRoom, room_key=room_key)
    if not _user_can_access_room(request.user, room):
        return HttpResponseForbidden("Not allowed")

    redis_client = _get_redis_client()
    if not redis_client:
        return JsonResponse({"error": "Upload service unavailable"}, status=503)

    current = redis_client.get(CHAT_ID_COUNTER)
    if current is None:
        max_db = ChatMessage.objects.aggregate(Max("redis_id"))["redis_id__max"] or 0
        redis_client.set(CHAT_ID_COUNTER, max_db)

    redis_id = int(redis_client.incr(CHAT_ID_COUNTER))

    with transaction.atomic():
        msg = ChatMessage.objects.create(
            room=room,
            sender=request.user,
            message=caption or None,
            message_type="file",
            redis_id=redis_id,
        )

        attachment = ChatAttachment.objects.create(
            message=msg,
            file=file,
            original_name=file.name,
        )

        file_url = attachment.file.url
        websocket_payload = {
            "id": msg.redis_id,
            "redis_id": msg.redis_id,
            "sender": _display_name(request.user),
            "sender_id": request.user.id,
            "profile_image": _avatar_url(request.user),
            "message": caption,
            "message_type": "file",
            "reply": None,
            "is_forwarded": False,
            "created_at": msg.created_at.isoformat(),
            "edited": False,
            "is_deleted": False,
            "time": timezone.localtime(msg.created_at).strftime("%H:%M"),
            "is_me": False,
            "file_url": file_url,
            "file_name": attachment.original_name,
        }

        def broadcast_uploaded_file():
            channel_layer = get_channel_layer()
            if not channel_layer:
                return

            async_to_sync(channel_layer.group_send)(
                f"chat_{room.room_key}",
                {
                    "type": "chat_send",
                    "data": websocket_payload,
                },
            )

        transaction.on_commit(broadcast_uploaded_file)

    return JsonResponse(
        {
            "id": msg.redis_id,
            "sender": _display_name(request.user),
            "sender_id": request.user.id,
            "file_url": file_url,
            "file_name": attachment.original_name,
            "message": caption,
            "time": timezone.localtime(msg.created_at).strftime("%H:%M"),
            "created_at": timezone.localtime(msg.created_at).isoformat(),
            "is_me": True,
            "is_delivered": False,
            "is_seen": False,
        }
    )


# ==========================================
# CHAT HOME
# ==========================================
@login_required
def chat_home(request):
    selected_filter = _normalize_filter(request.GET.get("filter"))
    filter_query = f"?filter={selected_filter}" if selected_filter else ""

    last_msg = (
        ChatMessage.objects.filter(
            Q(room__room_type="private", room__user1=request.user)
            | Q(room__room_type="private", room__user2=request.user)
            | Q(room__room_type="group", room__members__user=request.user)
        )
        .select_related("room")
        .order_by("-created_at")
        .first()
    )
    if last_msg:
        room_url = reverse("group_chat_room", kwargs={"room_key": last_msg.room.room_key})
        return redirect(f"{room_url}{filter_query}")

    last_room = (
        ChatRoom.objects.filter(
            Q(room_type="private", user1=request.user)
            | Q(room_type="private", user2=request.user)
            | Q(room_type="group", members__user=request.user)
        )
        .distinct()
        .order_by("-created_at")
        .first()
    )
    if last_room:
        room_url = reverse("group_chat_room", kwargs={"room_key": last_room.room_key})
        return redirect(f"{room_url}{filter_query}")

    context = _build_page_context(
        request,
        room=None,
        chat_type="home",
        chat_user=None,
        room_name="",
        no_chat=True,
    )
    return _render_chat_response(request, context)
from django.core.paginator import Paginator
from django.db.models import Q

@login_required
def archived_messages(request, room_key):
    user = request.user

    if user.role != "admin":
        return HttpResponseForbidden("Unauthorized access")

    room = get_object_or_404(ChatRoom, room_key=room_key)

    if not _user_can_access_room(user, room):
        return HttpResponseForbidden("Not allowed")

    search_query = request.GET.get("q", "").strip()

    archived_qs = ChatMessage.objects.filter(
        room=room,
        is_archived=True
    ).select_related("sender").order_by("-created_at")

    if search_query:
        archived_qs = archived_qs.filter(
            Q(message__icontains=search_query) |
            Q(sender__first_name__icontains=search_query) |
            Q(sender__last_name__icontains=search_query)
        )

    paginator = Paginator(archived_qs, 50)  # 50 per page
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    context = {
        "room": room,
        "room_key": room.room_key,
        "page_obj": page_obj,
        "search_query": search_query,
    }

    return render(request, "archived_messages.html", context)
