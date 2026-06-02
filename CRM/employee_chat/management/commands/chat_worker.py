import time
import json
import redis
from datetime import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.db import close_old_connections
from django.utils import timezone

from employee_chat.models import ChatRoom, ChatMessage, PinnedMessage, ChatRoomMember
from notifications.push import send_push_to_users


REDIS_URL = getattr(settings, "REDIS_URL", "redis://redis:6379/0")

# QUEUES
INSERT_QUEUE = "chat:message:queue"
EDIT_QUEUE = "chat:message:edit_queue"
DELETE_QUEUE = "chat:message:delete_queue"
STATUS_QUEUE = "chat:message:status_queue"
PUSH_QUEUE = "chat:push:queue"

# MAX RETRY
MAX_RETRY = 5

# PRESENCE / PUSH
PRESENCE_KEY = "chat:presence:user:{user_id}"
PUSH_COOLDOWN_KEY = "chat:push:cooldown:{user_id}:{room_key}"
PUSH_LAST_COUNT_KEY = "chat:push:last_count:{user_id}:{room_key}"
PUSH_ENQUEUED_KEY = "chat:push:queued:{message_id}"
PUSH_COOLDOWN_TTL_SECONDS = 15
PUSH_LAST_COUNT_TTL_SECONDS = 60 * 60 * 24 * 7

COOLDOWN_LUA = """
local cooldown_key = KEYS[1]
local last_count_key = KEYS[2]
local cooldown_ttl = tonumber(ARGV[1])
local last_count_ttl = tonumber(ARGV[2])

local existing = redis.call("GET", cooldown_key)
if existing then
    local new_count = redis.call("INCR", cooldown_key)
    local ttl = redis.call("TTL", cooldown_key)
    if ttl < 0 then
        redis.call("EXPIRE", cooldown_key, cooldown_ttl)
    end
    redis.call("SET", last_count_key, tostring(new_count), "EX", last_count_ttl)
    return {0, new_count, 0}
end

local prev_count = tonumber(redis.call("GET", last_count_key) or "0")
redis.call("SET", cooldown_key, "1", "EX", cooldown_ttl)
redis.call("SET", last_count_key, "1", "EX", last_count_ttl)

if prev_count > 1 then
    return {2, 1, prev_count}
end
return {1, 1, prev_count}
"""

Employee = get_user_model()


class Command(BaseCommand):
    help = "Background worker that reads Redis queues and writes chat operations into DB"

    def handle(self, *args, **options):

        while True:
            try:
                r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
                r.ping()
                break
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"Redis not ready: {e}"))
                time.sleep(2)

        self.stdout.write(self.style.SUCCESS("Chat Worker Started"))

        while True:
            close_old_connections()
            try:
                job = r.blpop([INSERT_QUEUE, EDIT_QUEUE, DELETE_QUEUE, STATUS_QUEUE, PUSH_QUEUE], timeout=1)
                if not job:
                    continue

                queue_name, payload = job

                if queue_name == INSERT_QUEUE:
                    self.process_insert(payload, r)
                elif queue_name == EDIT_QUEUE:
                    self.process_edit(payload, r)
                elif queue_name == DELETE_QUEUE:
                    self.process_delete(payload, r)
                elif queue_name == STATUS_QUEUE:
                    self.process_status(payload, r)
                elif queue_name == PUSH_QUEUE:
                    self.process_push(payload, r)

            except Exception as e:
                self.stdout.write(self.style.ERROR(f"Worker error: {e}"))
                time.sleep(2)

    # ==================================
    # INSERT MESSAGE
    # ==================================
    def process_insert(self, payload, r):
        data = json.loads(payload)

        msg_id = data["id"]
        room_key = data["room_key"]
        sender_id = data["sender_id"]
        message = data.get("message", "")
        reply_to_ref = data.get("reply_to_id")
        raw_is_forwarded = data.get("is_forwarded")
        is_forwarded = raw_is_forwarded is True or str(raw_is_forwarded).lower() in ("1", "true", "yes", "on")
        retry = int(data.get("retry", 0))

        existing_message = ChatMessage.objects.filter(redis_id=msg_id).select_related("room").first()
        if existing_message:
            self.enqueue_push_job(
                r=r,
                room_key=existing_message.room.room_key if existing_message.room_id else room_key,
                message_id=msg_id,
                sender_id=existing_message.sender_id or sender_id,
                message=existing_message.message if existing_message.message is not None else message,
                created_at=(existing_message.created_at.isoformat() if existing_message.created_at else data.get("created_at")),
            )
            return

        room = ChatRoom.objects.filter(room_key=room_key).first()

        # if room missing -> retry limited times
        if not room:
            if retry < MAX_RETRY:
                data["retry"] = retry + 1
                r.rpush(INSERT_QUEUE, json.dumps(data))
                time.sleep(0.3)
            else:
                self.stdout.write(self.style.ERROR(f"Room not found for message {msg_id}, dropped"))
            return

        created_at = timezone.now()
        if data.get("created_at"):
            try:
                created_at = datetime.fromisoformat(data["created_at"])
                if timezone.is_naive(created_at):
                    created_at = timezone.make_aware(created_at)
            except Exception:
                created_at = timezone.now()

        reply_to_msg = None
        if reply_to_ref not in (None, "", 0, "0"):
            try:
                reply_to_ref = int(reply_to_ref)
            except (TypeError, ValueError):
                reply_to_ref = None

            if reply_to_ref:
                reply_to_msg = (
                    ChatMessage.objects.filter(
                        Q(redis_id=reply_to_ref) | Q(id=reply_to_ref),
                        room=room,
                    )
                    .order_by("-id")
                    .first()
                )

        ChatMessage.objects.create(
            redis_id=msg_id,
            room=room,
            sender_id=sender_id,
            message=message,
            reply_to=reply_to_msg,
            is_forwarded=is_forwarded,
            created_at=created_at,
        )

        self.enqueue_push_job(
            r=r,
            room_key=room_key,
            message_id=msg_id,
            sender_id=sender_id,
            message=message,
            created_at=created_at.isoformat(),
        )

        self.stdout.write(self.style.SUCCESS(f"Saved ChatMessage #{msg_id}"))

    # ==================================
    # EDIT MESSAGE
    # ==================================
    def process_edit(self, payload, r):
        data = json.loads(payload)

        msg_id = data["id"]
        room_key = data.get("room_key")
        new_text = data["message"]
        retry = int(data.get("retry", 0))

        qs = ChatMessage.objects.filter(Q(redis_id=msg_id) | Q(id=msg_id))

        # extra safety: ensure correct room
        if room_key:
            qs = qs.filter(room__room_key=room_key)

        updated = qs.update(
            message=new_text,
            is_edited=True,
            edited_at=timezone.now(),
        )

        if updated == 0:
            if retry < MAX_RETRY:
                data["retry"] = retry + 1
                r.rpush(EDIT_QUEUE, json.dumps(data))
                time.sleep(0.3)
            else:
                self.stdout.write(self.style.ERROR(f"Edit failed msg {msg_id}, dropped"))
            return

        self.stdout.write(self.style.WARNING(f"Edited ChatMessage #{msg_id}"))

    # ==================================
    # DELETE MESSAGE (SOFT DELETE)
    # ==================================
    def process_delete(self, payload, r):
        data = json.loads(payload)

        msg_id = data["id"]
        room_key = data.get("room_key")
        retry = int(data.get("retry", 0))

        qs = ChatMessage.objects.filter(Q(redis_id=msg_id) | Q(id=msg_id))

        if room_key:
            qs = qs.filter(room__room_key=room_key)

        updated = qs.update(
            is_deleted=True,
            deleted_at=timezone.now(),
        )

        if updated > 0:
            pin_qs = PinnedMessage.objects.filter(
                Q(message__redis_id=msg_id) | Q(message_id=msg_id),
            )
            if room_key:
                pin_qs = pin_qs.filter(room__room_key=room_key)
            pin_qs.delete()

        if updated == 0:
            if retry < MAX_RETRY:
                data["retry"] = retry + 1
                r.rpush(DELETE_QUEUE, json.dumps(data))
                time.sleep(0.3)
            else:
                self.stdout.write(self.style.ERROR(f"Delete failed msg {msg_id}, dropped"))
            return

        self.stdout.write(self.style.ERROR(f"Soft Deleted ChatMessage #{msg_id}"))

    # ==================================
    # UPDATE MESSAGE STATUS (DELIVERED / SEEN)
    # ==================================
    def process_status(self, payload, r):
        data = json.loads(payload)

        msg_ids = data.get("ids", [])
        room_key = data.get("room_key")
        user_id = data.get("user_id")
        status = data.get("status")  # "delivered" or "seen"
        retry = int(data.get("retry", 0))

        if not msg_ids or not status:
            return

        # Parse timestamp
        timestamp = timezone.now()
        if data.get("timestamp"):
            try:
                timestamp = datetime.fromisoformat(data["timestamp"])
                if timezone.is_naive(timestamp):
                    timestamp = timezone.make_aware(timestamp)
            except Exception:
                timestamp = timezone.now()

        # Build query for messages
        qs = ChatMessage.objects.filter(
            Q(redis_id__in=msg_ids) | Q(id__in=msg_ids)
        )

        if room_key:
            qs = qs.filter(room__room_key=room_key)

        # IMPORTANT: Only update messages NOT sent by this user
        qs = qs.exclude(sender_id=user_id)

        updated = 0

        # Update based on status type
        if status == "delivered":
            # Only update if not already delivered
            updated = qs.filter(is_delivered=False).update(
                is_delivered=True,
                delivered_at=timestamp,
            )
            if updated > 0:
                self.stdout.write(self.style.SUCCESS(f"Delivered {updated} message(s) - IDs: {msg_ids}"))

        elif status == "seen":
            # First, update messages that are already delivered
            already_delivered = qs.filter(is_seen=False, is_delivered=True).update(
                is_seen=True,
                seen_at=timestamp,
            )

            # Then, update messages that are NOT yet delivered (mark both seen AND delivered)
            not_delivered = qs.filter(is_seen=False, is_delivered=False).update(
                is_seen=True,
                seen_at=timestamp,
                is_delivered=True,
                delivered_at=timestamp,
            )

            updated = already_delivered + not_delivered

            if updated > 0:
                self.stdout.write(self.style.SUCCESS(f"Seen {updated} message(s) - IDs: {msg_ids}"))

        # If no messages found and retry allowed
        if updated == 0 and qs.count() == 0:
            if retry < MAX_RETRY:
                data["retry"] = retry + 1
                r.rpush(STATUS_QUEUE, json.dumps(data))
                time.sleep(0.3)
            else:
                self.stdout.write(self.style.ERROR(f"Status update failed for IDs {msg_ids}, dropped"))

    # ==================================
    # PUSH NOTIFICATIONS
    # ==================================
    def process_push(self, payload, r):
        try:
            data = json.loads(payload)
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Push payload parse error: {e}"))
            return

        room_key = data.get("room_key")
        message_id = self.to_int(data.get("message_id"))
        sender_id = self.to_int(data.get("sender_id"))

        if not room_key or message_id is None:
            return

        room = ChatRoom.objects.filter(room_key=room_key).first()
        if not room:
            self.stdout.write(self.style.WARNING(f"Push skipped, room missing: {room_key}"))
            return

        message_obj = (
            ChatMessage.objects.filter(room=room)
            .filter(Q(redis_id=message_id) | Q(id=message_id))
            .select_related("sender")
            .order_by("-id")
            .first()
        )
        if not message_obj:
            self.stdout.write(self.style.WARNING(f"Push skipped, message missing: {message_id} in {room_key}"))
            return

        if message_obj.is_deleted:
            return

        if sender_id is None:
            sender_id = message_obj.sender_id
        if sender_id is None:
            self.stdout.write(self.style.WARNING(f"Push skipped, sender missing for message: {message_id}"))
            return

        sender = message_obj.sender if message_obj.sender_id == sender_id else Employee.objects.filter(id=sender_id).first()
        if not sender:
            self.stdout.write(self.style.WARNING(f"Push skipped, sender user missing: {sender_id}"))
            return

        message_text = message_obj.message if message_obj.message is not None else data.get("message", "")
        preview = self.build_message_preview(message_text)
        sender_name = self.display_name(sender)
        created_at = data.get("created_at") or (message_obj.created_at.isoformat() if message_obj.created_at else "")

        receivers = self.get_room_receivers(room, sender_id)
        if not receivers:
            return

        for receiver in receivers:
            try:
                presence_status = self.get_presence_status(r, receiver.id)
                if presence_status is None:
                    continue

                if presence_status != "offline":
                    self.clear_push_state(r, receiver.id, room.room_key)
                    continue

                cooldown_result = self.apply_push_cooldown(r, receiver.id, room.room_key)
                if not cooldown_result:
                    continue

                action = cooldown_result["action"]
                if action == "none":
                    continue

                title, body = self.build_push_message(
                    room=room,
                    sender_name=sender_name,
                    preview=preview,
                    action=action,
                    summary_count=cooldown_result.get("summary_count", 0),
                )
                if not title or not body:
                    continue

                data_payload = {
                    "type": "chat_message",
                    "room_key": str(room.room_key),
                    "room_type": str(room.room_type or ""),
                    "message_id": str(message_id),
                    "sender_id": str(sender_id),
                    "mode": str(action),
                    "created_at": str(created_at or ""),
                }

                result = send_push_to_users(
                    users=[receiver],
                    title=title,
                    body=body,
                    data_payload=data_payload,
                )

                if not result.get("success"):
                    self.stdout.write(
                        self.style.WARNING(
                            f"Push not sent for user {receiver.id} in room {room.room_key}: {result.get('msg', 'no tokens')}"
                        )
                    )
                    continue

                if result.get("failure_count", 0) > 0:
                    self.stdout.write(
                        self.style.WARNING(
                            f"Push partial failure for user {receiver.id} in room {room.room_key}: {result.get('failure_count')}"
                        )
                    )

            except Exception as e:
                self.stdout.write(self.style.ERROR(f"Push processing failed for user {getattr(receiver, 'id', '?')}: {e}"))
                continue

    def enqueue_push_job(self, r, room_key, message_id, sender_id, message, created_at):
        if not room_key:
            return

        msg_id = self.to_int(message_id)
        user_id = self.to_int(sender_id)
        if msg_id is None or user_id is None:
            return

        try:
            dedupe_key = PUSH_ENQUEUED_KEY.format(message_id=msg_id)
            queued = r.set(dedupe_key, "1", ex=60 * 60 * 24, nx=True)
            if not queued:
                return

            push_payload = {
                "room_key": room_key,
                "message_id": msg_id,
                "sender_id": user_id,
                "message": message if message is not None else "",
                "created_at": created_at if created_at else timezone.now().isoformat(),
            }
            r.rpush(PUSH_QUEUE, json.dumps(push_payload))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Failed to enqueue push job for message {msg_id}: {e}"))

    def get_room_receivers(self, room, sender_id):
        if room.room_type == "private":
            user_ids = {room.user1_id, room.user2_id}
            user_ids.discard(None)
            user_ids.discard(sender_id)
            if not user_ids:
                return []
            return list(Employee.objects.filter(id__in=user_ids))

        member_qs = (
            ChatRoomMember.objects.filter(room=room)
            .exclude(user_id=sender_id)
            .select_related("user")
        )
        users = []
        for member in member_qs:
            if member.user_id and member.user:
                users.append(member.user)
        return users

    def get_presence_status(self, r, user_id):
        presence_key = PRESENCE_KEY.format(user_id=user_id)
        try:
            row = r.hgetall(presence_key)
        except redis.RedisError as e:
            self.stdout.write(self.style.ERROR(f"Presence lookup failed for user {user_id}: {e}"))
            return None

        if not isinstance(row, dict):
            return "offline"

        raw_status = row.get("status", "offline")
        try:
            status = str(raw_status).strip().lower()
        except Exception:
            status = "offline"

        if status not in {"online", "idle", "offline"}:
            status = "offline"

        return status

    def clear_push_state(self, r, user_id, room_key):
        cooldown_key = PUSH_COOLDOWN_KEY.format(user_id=user_id, room_key=room_key)
        last_count_key = PUSH_LAST_COUNT_KEY.format(user_id=user_id, room_key=room_key)
        try:
            r.delete(cooldown_key, last_count_key)
        except redis.RedisError:
            return

    def apply_push_cooldown(self, r, user_id, room_key):
        cooldown_key = PUSH_COOLDOWN_KEY.format(user_id=user_id, room_key=room_key)
        last_count_key = PUSH_LAST_COUNT_KEY.format(user_id=user_id, room_key=room_key)

        try:
            result = r.eval(
                COOLDOWN_LUA,
                2,
                cooldown_key,
                last_count_key,
                PUSH_COOLDOWN_TTL_SECONDS,
                PUSH_LAST_COUNT_TTL_SECONDS,
            )
        except redis.RedisError as e:
            self.stdout.write(self.style.ERROR(f"Cooldown evaluation failed for user {user_id} room {room_key}: {e}"))
            return None

        if not isinstance(result, (list, tuple)) or len(result) < 3:
            return None

        try:
            action_code = int(result[0])
            summary_count = int(result[2])
        except (TypeError, ValueError):
            return None

        if action_code == 0:
            return {"action": "none", "summary_count": 0}
        if action_code == 1:
            return {"action": "immediate", "summary_count": 0}
        if action_code == 2:
            return {"action": "summary", "summary_count": max(2, summary_count)}
        return None

    def build_push_message(self, room, sender_name, preview, action, summary_count):
        safe_sender = sender_name or "Someone"

        if room.room_type == "private":
            title = f"New message from {safe_sender}"
            if action == "summary":
                body = f"You have {summary_count} new messages from {safe_sender}"
            else:
                body = preview
            return title, body

        group_name = self.room_name(room)
        title = group_name
        if action == "summary":
            body = f"You have {summary_count} new messages in {group_name}"
        else:
            body = f"{safe_sender}: {preview}"
        return title, body

    def room_name(self, room):
        name = (room.name or room.room_key or "Group Chat")
        return str(name).strip() or "Group Chat"

    def display_name(self, user):
        full_name = ""
        try:
            full_name = (user.get_full_name() or "").strip()
        except Exception:
            full_name = ""
        if full_name:
            return full_name

        first_name = str(getattr(user, "first_name", "") or "").strip()
        if first_name:
            return first_name

        username = str(getattr(user, "username", "") or "").strip()
        if username:
            return username

        return "User"

    def build_message_preview(self, message):
        text = (message or "").replace("\r", " ").replace("\n", " ").strip()
        if not text:
            text = "Sent an attachment"
        return text[:120]

    def to_int(self, value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
