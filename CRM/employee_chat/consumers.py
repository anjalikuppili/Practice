import json
import redis
from datetime import datetime
from django.conf import settings
from django.utils import timezone
from django.db.models import Count, Max, Q
from django.contrib.auth import get_user_model

from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from loginapp.websocket_control import GLOBAL_LOGOUT_GROUP

from .models import ChatRoom, ChatMessage, ChatRoomMember, ChatClearHistory, PinnedMessage


# Redis host fallback.
REDIS_URL = getattr(settings, "REDIS_URL", "redis://redis:6379/0")

# Redis Queues
CHAT_INSERT_QUEUE = "chat:message:queue"
CHAT_EDIT_QUEUE = "chat:message:edit_queue"
CHAT_DELETE_QUEUE = "chat:message:delete_queue"

# MODIFIED: Add status update queue
CHAT_STATUS_QUEUE = "chat:message:status_queue"

# Redis Counter
CHAT_ID_COUNTER = "chat:message:id_counter"

PRESENCE_KEY = "chat:presence:user:{user_id}"
PRESENCE_CONNECTIONS_KEY = "chat:presence:connections:{user_id}"
PRESENCE_GROUP = "chat_presence_stream"

Employee = get_user_model()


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


class ChatConsumer(AsyncWebsocketConsumer):

    async def connect(self):
        self.user = self.scope["user"]
        self.owned_pending_ids = set()
        self.user_group_name = f"chat_user_{getattr(self.user, 'id', 'anon')}"

        if self.user.is_anonymous:
            await self.close()
            return

        self.room_key = self.scope["url_route"]["kwargs"]["room_key"]
        self.room_group_name = f"chat_{self.room_key}"

        ok = await self.get_or_create_room()
        if not ok:
            await self.close()
            return

        allowed = await self.check_permission()
        if not allowed:
            await self.close()
            return

        await self.mark_group_room_seen_now()

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.channel_layer.group_add(self.user_group_name, self.channel_name)
        await self.channel_layer.group_add(PRESENCE_GROUP, self.channel_name)
        await self.channel_layer.group_add(GLOBAL_LOGOUT_GROUP, self.channel_name)
        await self.accept()

        presence_payload = await self.mark_presence_connected()
        if presence_payload:
            await self.broadcast_presence_update(presence_payload)

    async def disconnect(self, close_code):

        # Room group
        if hasattr(self, "room_group_name") and self.room_group_name:
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )

        # User personal group
        if hasattr(self, "user_group_name") and self.user_group_name:
            await self.channel_layer.group_discard(
                self.user_group_name,
                self.channel_name
            )

        # Presence stream group
        await self.channel_layer.group_discard(
            PRESENCE_GROUP,
            self.channel_name
        )

        # Presence handling
        if getattr(self, "user", None) and not self.user.is_anonymous:
            presence_payload = await self.mark_presence_disconnected()
            if presence_payload:
                await self.broadcast_presence_update(presence_payload)


    async def force_logout(self, event):
        payload = {
            "type": "force_logout",
            "message": "Session expired by admin",
        }
        if hasattr(self, "send_json"):
            await self.send_json(payload)
        else:
            await self.send(text_data=json.dumps(payload))
        await self.close()

    async def receive(self, text_data):
        try:
            data = json.loads(text_data or "{}")
        except Exception:
            return
        action = data.get("action")

        # ================= LOAD HISTORY =================
        if action == "load_last":
            limit = int(data.get("limit", 50))
            before_id = data.get("before_id")

            messages = await self.get_last_messages(limit, before_id)

            response_type = "history_more" if before_id else "history"

            await self.send(text_data=json.dumps({
                "type": response_type,
                "data": messages
            }))
            return

        # Keep websocket alive across proxies/mobile networks.
        if action == "ping":
            await self.touch_presence_connection()
            await self.send(text_data=json.dumps({"type": "pong"}))
            return

        if action == "presence":
            status = (data.get("status") or "").strip().lower()
            if status not in {"online", "idle", "offline"}:
                return

            presence_payload = await self.update_presence_status(status)
            if presence_payload:
                await self.broadcast_presence_update(presence_payload)
            return

        if action == "typing":
            raw_is_typing = data.get("is_typing")
            is_typing = raw_is_typing is True or str(raw_is_typing).lower() in ("1", "true", "yes", "on")
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    "type": "chat_typing",
                    "data": {
                        "room_key": self.room_key,
                        "user_id": self.user.id,
                        "sender_name": self._sender_name(),
                        "is_typing": is_typing,
                        "timestamp": timezone.now().isoformat(),
                    },
                },
            )
            return

        # ================= SEND MESSAGE =================
        if action == "send":
            # Do not strip here: preserve whitespace for code messages.
            message_text_raw = data.get("message") or ""
            message_type = (data.get("message_type") or "text")
            if message_type not in {"text", "code", "file"}:
                message_type = "text"
            message_text = message_text_raw
            reply_to_ref = data.get("reply_to_id")
            raw_is_forwarded = data.get("is_forwarded")
            is_forwarded = raw_is_forwarded is True or str(raw_is_forwarded).lower() in ("1", "true", "yes", "on")

            if not message_text:
                return

            # Validate length based on message type
            if message_type == "code":
                max_len = getattr(settings, "CHAT_MESSAGE_MAX_LENGTH", 15000)
            else:
                # keep a safer limit for normal text
                max_len = 5000

            if len(message_text) > max_len:
                await self.send(text_data=json.dumps({
                    "type": "error",
                    "message": "Message too long"
                }))
                return

            msg_id = await self.redis_next_id()
            self.owned_pending_ids.add(msg_id)

            reply_meta = None
            reply_to_ref = None

            raw_reply = data.get("reply")

            if raw_reply and isinstance(raw_reply, dict):
                try:
                    reply_to_ref = int(raw_reply.get("id"))
                except (TypeError, ValueError):
                    reply_to_ref = None

                if reply_to_ref:
                    reply_meta = await self.resolve_reply_metadata(reply_to_ref)
            payload = {
                "id": msg_id,
                "room_key": self.room_key,
                "sender_id": self.user.id,
                "message": message_text,
                "message_type": message_type,
                "reply_to_id": reply_to_ref,
                "is_forwarded": is_forwarded,
                "created_at": timezone.now().isoformat()
            }

            # Keep async worker flow, but persist immediately as well so refresh
            # does not lose newly sent messages while queue is still processing.


            await self.channel_layer.group_send(self.room_group_name, {
                "type": "chat_send",
                "data": {
                    "id": msg_id,
                    "redis_id": msg_id,
                    "sender": self.user.first_name,
                    "sender_id": self.user.id,
                    "profile_image": self.user.image.url if getattr(self.user, "image", None) else "",
                    "message": message_text,
                    "message_type": message_type,
                    "reply": reply_meta,
                    "is_forwarded": is_forwarded,
                    "created_at": payload["created_at"],
                    "edited": False,
                    "is_deleted": False,
                    "time": timezone.localtime(timezone.now()).strftime("%H:%M"),
                    "is_me": msg_id in self.owned_pending_ids,
                }
            })
            await self.persist_send(payload)

            await self.redis_push(CHAT_INSERT_QUEUE, payload)
            
            await self.notify_room_activity({
                "room_key": self.room_key,
                "message": message_text,
                "sender_id": self.user.id,
                "sender": self.user.first_name,
                "created_at": payload["created_at"],
                "time": timezone.localtime(timezone.now()).strftime("%H:%M"),
            })
            return

        # ================= EDIT MESSAGE =================
        if action == "edit":
            try:
                msg_id = int(data.get("id"))
            except (TypeError, ValueError):
                return

            msg_type = (data.get("message_type") or "text").strip().lower()
            if msg_type not in {"text", "code", "file"}:
                msg_type = "text"
            raw_text = data.get("message") or ""
            new_text = raw_text if msg_type == "code" else raw_text.strip()
            if not new_text:
                return

            allowed = await self.can_edit_message(msg_id)
            if not allowed:
                await self.send(text_data=json.dumps({
                    "type": "error",
                    "message": "Not allowed"
                }))
                return

            payload = {
                "id": msg_id,
                "room_key": self.room_key,
                "sender_id": self.user.id,
                "message": new_text,
                "edited_at": timezone.now().isoformat()
            }

            # Worker will update DB.
            await self.redis_push(CHAT_EDIT_QUEUE, payload)

            await self.channel_layer.group_send(self.room_group_name, {
                "type": "chat_edit",
                "data": {
                    "id": msg_id,
                    "message": new_text,
                    "message_type": msg_type,
                    "edited": True
                }
            })
            return

        # ================= DELETE MESSAGE =================
        if action == "delete":
            try:
                msg_id = int(data.get("id"))
            except (TypeError, ValueError):
                return

            allowed = await self.can_edit_message(msg_id)
            if not allowed:
                await self.send(text_data=json.dumps({
                    "type": "error",
                    "message": "Not allowed"
                }))
                return

            payload = {
                "id": msg_id,
                "room_key": self.room_key,
                "sender_id": self.user.id,
                "deleted_at": timezone.now().isoformat()
            }

            # Worker will update DB.
            await self.redis_push(CHAT_DELETE_QUEUE, payload)

            await self.channel_layer.group_send(self.room_group_name, {
                "type": "chat_delete",
                "id": msg_id
            })
            return

        # ================= FILE BROADCAST =================
        if action == "file":
            file_data = data.get("data", {})

            await self.channel_layer.group_send(self.room_group_name, {
                "type": "chat_file",
                "data": file_data
            })
            await self.notify_room_activity({
                "room_key": self.room_key,
                "message": file_data.get("message") or "",
                "file_name": file_data.get("file_name") or "Attachment",
                "sender_id": self.user.id,
                "sender": self.user.first_name,
                "created_at": file_data.get("created_at") or timezone.now().isoformat(),
                "time": file_data.get("time") or timezone.localtime(timezone.now()).strftime("%H:%M"),
                "is_file": True,
            })
            return

        # MODIFIED: ================= DELIVERED STATUS =================
        if action == "delivered":
            msg_ids = data.get("ids", [])
            if not msg_ids:
                return

            # Check if this is a private chat
            is_private = await self.is_private_chat()
            if not is_private:
                return

            # Queue status update for worker
            payload = {
                "ids": msg_ids,
                "room_key": self.room_key,
                "user_id": self.user.id,
                "status": "delivered",
                "timestamp": timezone.now().isoformat()
            }
            await self.redis_push(CHAT_STATUS_QUEUE, payload)

            # Broadcast delivered status to room (sender will receive it)
            await self.channel_layer.group_send(self.room_group_name, {
                "type": "chat_delivered",
                "ids": msg_ids,
                "user_id": self.user.id
            })
            return

        # MODIFIED: ================= SEEN/READ STATUS =================
        if action == "seen":
            msg_ids = data.get("ids", [])
            if not msg_ids:
                return

            # Check if this is a private chat
            is_private = await self.is_private_chat()
            if not is_private:
                return

            # Queue status update for worker
            payload = {
                "ids": msg_ids,
                "room_key": self.room_key,
                "user_id": self.user.id,
                "status": "seen",
                "timestamp": timezone.now().isoformat()
            }
            await self.redis_push(CHAT_STATUS_QUEUE, payload)

            # Broadcast seen status to room (sender will receive it)
            await self.channel_layer.group_send(self.room_group_name, {
                "type": "chat_seen",
                "ids": msg_ids,
                "user_id": self.user.id
            })
            await self.notify_unread_for_room_members()
            return

    # ================= EVENTS =================

    async def chat_send(self, event):
        # MODIFIED: Send delivered status immediately if receiver is connected
        msg_id = event["data"]["id"]
        sender_id = event["data"]["sender_id"]
        
        # If I'm not the sender and this is private chat, send delivered status
        if sender_id != self.user.id:
            is_private = await self.is_private_chat()
            if is_private:
                # Send delivered status back
                await self.channel_layer.group_send(self.room_group_name, {
                    "type": "chat_delivered",
                    "ids": [msg_id],
                    "user_id": self.user.id
                })
                
                # Queue for DB update
                payload = {
                    "ids": [msg_id],
                    "room_key": self.room_key,
                    "user_id": self.user.id,
                    "status": "delivered",
                    "timestamp": timezone.now().isoformat()
                }
                await self.redis_push(CHAT_STATUS_QUEUE, payload)
            else:
                await self.mark_group_room_seen_now()
        
        await self.send(text_data=json.dumps({
            "type": "send",
            "data": event["data"]
        }))

    async def chat_edit(self, event):
        await self.send(text_data=json.dumps({
            "type": "edit",
            "data": event["data"]
        }))

    async def chat_delete(self, event):
        await self.send(text_data=json.dumps({
            "type": "delete",
            "id": event["id"]
        }))

    async def chat_file(self, event):
        await self.send(text_data=json.dumps({
            "type": "file",
            "data": event["data"]
        }))

    async def members_added_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "members_added",
            "data": event.get("data", {})
        }))

    async def group_updated_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "group_updated",
            "data": event.get("data", {})
        }))

    async def member_removed_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "member_removed",
            "data": event.get("data", {})
        }))

    async def member_left_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "member_left",
            "data": event.get("data", {})
        }))

    async def pin_message_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "pin_message",
            "data": event.get("data", {}),
        }))

    async def unpin_message_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "unpin_message",
            "data": event.get("data", {}),
        }))

    # MODIFIED: New event handlers for status updates
    async def chat_delivered(self, event):
        await self.send(text_data=json.dumps({
            "type": "delivered",
            "ids": event["ids"],
            "user_id": event["user_id"]
        }))

    async def chat_seen(self, event):
        await self.send(text_data=json.dumps({
            "type": "seen",
            "ids": event["ids"],
            "user_id": event["user_id"]
        }))

    async def chat_typing(self, event):
        await self.send(text_data=json.dumps({
            "type": "typing",
            "data": event.get("data", {}),
        }))

    async def chat_unread_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "unread_update",
            "data": event.get("data", {}),
        }))

    async def chat_sidebar_update_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "sidebar_update",
            "data": event.get("data", {}),
        }))

    async def presence_update_event(self, event):
        await self.send(text_data=json.dumps({
            "type": "presence_update",
            "data": event.get("data", {}),
        }))

    # ================= REDIS HELPERS =================

    async def redis_next_id(self):
        return await database_sync_to_async(self._redis_next_id_sync)()

    async def redis_push(self, queue, payload):
        await database_sync_to_async(self._redis_push_sync)(queue, payload)

    def _redis_next_id_sync(self):
        r = redis.Redis.from_url(REDIS_URL, decode_responses=True)

        current = r.get(CHAT_ID_COUNTER)

        if current is None:
            max_db = ChatMessage.objects.aggregate(Max("redis_id"))["redis_id__max"] or 0
            r.set(CHAT_ID_COUNTER, max_db)

        return int(r.incr(CHAT_ID_COUNTER))

    def _redis_push_sync(self, queue, payload):
        try:
            r = redis.Redis.from_url(REDIS_URL, decode_responses=True)
            r.rpush(queue, json.dumps(payload))
        except Exception:
            return

    async def broadcast_presence_update(self, payload):
        await self.channel_layer.group_send(
            PRESENCE_GROUP,
            {"type": "presence_update_event", "data": payload},
        )

    async def notify_room_activity(self, payload):
        member_ids = await self.get_room_member_ids()
        if not member_ids:
            return

        sidebar_payload = await self.build_sidebar_payload(payload)
        if sidebar_payload:
            for member_id in member_ids:
                await self.channel_layer.group_send(
                    f"chat_user_{member_id}",
                    {"type": "chat_sidebar_update_event", "data": sidebar_payload},
                )

        await self.notify_unread_for_members(member_ids)

    async def notify_unread_for_room_members(self):
        member_ids = await self.get_room_member_ids()
        await self.notify_unread_for_members(member_ids)

    async def notify_unread_for_members(self, member_ids):
        for member_id in member_ids:
            unread_data = await self.get_unread_payload_for_user(member_id)
            await self.channel_layer.group_send(
                f"chat_user_{member_id}",
                {"type": "chat_unread_event", "data": unread_data},
            )

    # ================= DB METHODS =================

    @database_sync_to_async
    def get_or_create_room(self):

        if self.room_key.startswith("group_") or self.room_key == "employee_group_chat":
            return ChatRoom.objects.filter(room_key=self.room_key, room_type="group").exists()

        if self.room_key.startswith("private_"):
            parts = self.room_key.split("_")
            if len(parts) == 3:
                try:
                    user1_id = int(parts[1])
                    user2_id = int(parts[2])
                except (TypeError, ValueError):
                    return False

                ChatRoom.objects.get_or_create(
                    room_key=self.room_key,
                    defaults={
                        "room_type": "private",
                        "user1_id": user1_id,
                        "user2_id": user2_id
                    }
                )
                return True

        return False

    @database_sync_to_async
    def check_permission(self):
        room = ChatRoom.objects.get(room_key=self.room_key)

        if room.room_type == "group":
            return ChatRoomMember.objects.filter(room=room, user=self.user).exists()

        if room.room_type == "private":
            return self.user.id in [room.user1_id, room.user2_id]

        return False

    # MODIFIED: New helper to check if room is private
    @database_sync_to_async
    def is_private_chat(self):
        room = ChatRoom.objects.get(room_key=self.room_key)
        return room.room_type == "private"

    @database_sync_to_async
    def mark_group_room_seen_now(self):
        ChatRoomMember.objects.filter(
            room__room_key=self.room_key,
            room__room_type="group",
            user=self.user,
        ).update(last_seen_at=timezone.now())

    @database_sync_to_async
    def get_room_member_ids(self):
        room = ChatRoom.objects.filter(room_key=self.room_key).first()
        if not room:
            return []
        if room.room_type == "private":
            ids = [room.user1_id, room.user2_id]
            return [user_id for user_id in ids if user_id]
        return list(ChatRoomMember.objects.filter(room=room).values_list("user_id", flat=True))

    @database_sync_to_async
    def build_sidebar_payload(self, payload):
        room = ChatRoom.objects.filter(room_key=self.room_key).first()
        if not room:
            return {}

        message = (payload.get("message") or "").strip()
        file_name = (payload.get("file_name") or "").strip()
        is_file = bool(payload.get("is_file"))

        if is_file and message and file_name:
            preview = f"{message} - {file_name}"
        elif is_file:
            preview = file_name or "Attachment"
        else:
            preview = message or "New message"

        return {
            "room_key": room.room_key,
            "room_type": room.room_type,
            "room_name": room.name or room.room_key,
            "message_preview": preview[:120],
            "sender_id": payload.get("sender_id"),
            "sender_name": payload.get("sender") or self.user.first_name,
            "created_at": payload.get("created_at"),
            "time": payload.get("time"),
        }

    @database_sync_to_async
    def get_unread_payload_for_user(self, user_id):
        user = Employee.objects.filter(id=user_id).first()
        if not user:
            return {"private": {}, "group": {}, "total_unread": 0, "filters": {"all": 0, "personal": 0, "groups": 0}}

        private_counts = {}
        group_counts = {}

        private_rooms = list(
            ChatRoom.objects.filter(room_type="private")
            .filter(Q(user1_id=user.id) | Q(user2_id=user.id))
            .only("id", "user1_id", "user2_id")
        )
        memberships = list(
            ChatRoomMember.objects.filter(user=user, room__room_type="group")
            .select_related("room")
        )

        all_room_ids = list({room.id for room in private_rooms} | {membership.room_id for membership in memberships})
        clear_map = {
            row["room_id"]: row["cleared_at"]
            for row in ChatClearHistory.objects.filter(user=user, room_id__in=all_room_ids).values("room_id", "cleared_at")
        }

        private_room_ids = [room.id for room in private_rooms]
        private_threshold_map = {
            room.id: clear_map.get(room.id)
            for room in private_rooms
            if clear_map.get(room.id)
        }
        # Performance optimization: one grouped unread query instead of per-room count queries.
        private_room_unread_map = _aggregate_unread_counts_by_room(
            private_room_ids,
            private_threshold_map,
            sender_id=user.id,
            require_unseen=True,
        )
        for room in private_rooms:
            other_id = room.user2_id if room.user1_id == user.id else room.user1_id
            if not other_id:
                continue
            count = int(private_room_unread_map.get(room.id, 0))
            if count > 0:
                private_counts[str(other_id)] = count

        group_room_ids = [membership.room_id for membership in memberships]
        group_threshold_map = {}
        for membership in memberships:
            threshold = membership.last_seen_at or membership.joined_at
            clear_at = clear_map.get(membership.room_id)
            if clear_at and (threshold is None or clear_at > threshold):
                threshold = clear_at
            if threshold:
                group_threshold_map[membership.room_id] = threshold

        # Performance optimization: group unread counts are aggregated in one query.
        group_room_unread_map = _aggregate_unread_counts_by_room(
            group_room_ids,
            group_threshold_map,
            sender_id=user.id,
            require_unseen=False,
        )
        for membership in memberships:
            count = int(group_room_unread_map.get(membership.room_id, 0))
            if count > 0:
                group_counts[membership.room.room_key] = count

        personal_total = sum(private_counts.values())
        groups_total = sum(group_counts.values())
        return {
            "private": private_counts,
            "group": group_counts,
            "total_unread": personal_total + groups_total,
            "filters": {
                "all": personal_total + groups_total,
                "personal": personal_total,
                "groups": groups_total,
            },
        }

    @database_sync_to_async
    def resolve_reply_metadata(self, reply_to_ref):
        if reply_to_ref in (None, "", 0, "0"):
            return None

        try:
            reply_to_ref = int(reply_to_ref)
        except (TypeError, ValueError):
            return None

        msg = (
            ChatMessage.objects.filter(
                Q(redis_id=reply_to_ref) | Q(id=reply_to_ref),
                room__room_key=self.room_key,
            )
            .select_related("sender")
            .order_by("-id")
            .first()
        )

        if not msg:
            return None

        preview = "Attachment"
        if msg.is_deleted:
            preview = "Original message unavailable"
        elif msg.message:
            preview = msg.message.strip()[:120]
        elif msg.attachments.exists():
            preview = "Attachment"

        sender_name = (
            msg.sender.get_full_name().strip()
            or msg.sender.first_name
            or getattr(msg.sender, "username", "User")
        )

        return {
            "id": msg.redis_id if msg.redis_id else msg.id,
            "sender": sender_name,
            "preview": preview,
            "is_deleted": bool(msg.is_deleted),
        }

    def _sender_name(self):
        return (
            self.user.get_full_name().strip()
            or self.user.first_name
            or getattr(self.user, "username", "User")
        )

    # Safe lookup for pending/queued messages.
    @database_sync_to_async
    def can_edit_message(self, msg_id):

        msg = ChatMessage.objects.filter(
            Q(redis_id=msg_id) | Q(id=msg_id),
            room__room_key=self.room_key
        ).order_by("-id").first()

        # if not saved yet in DB, allow if it was sent by this websocket session
        if not msg:
            return msg_id in self.owned_pending_ids

        if msg.sender_id == self.user.id:
            return True

        if self.user.is_superuser:
            return True

        return False

    def _presence_client(self):
        return redis.Redis.from_url(REDIS_URL, decode_responses=True)

    @database_sync_to_async
    def mark_presence_connected(self):
        try:
            redis_client = self._presence_client()
            now = timezone.now().isoformat()
            conn_key = PRESENCE_CONNECTIONS_KEY.format(user_id=self.user.id)
            presence_key = PRESENCE_KEY.format(user_id=self.user.id)

            redis_client.incr(conn_key)
            redis_client.expire(conn_key, 300)
            redis_client.hset(presence_key, mapping={"status": "online", "last_seen": now})
            redis_client.expire(presence_key, 60 * 60 * 24 * 7)

            return {"user_id": self.user.id, "status": "online", "last_seen": now}
        except Exception:
            return None

    @database_sync_to_async
    def touch_presence_connection(self):
        try:
            redis_client = self._presence_client()
            conn_key = PRESENCE_CONNECTIONS_KEY.format(user_id=self.user.id)
            presence_key = PRESENCE_KEY.format(user_id=self.user.id)
            if redis_client.exists(conn_key):
                redis_client.expire(conn_key, 300)
            if not redis_client.exists(presence_key):
                now = timezone.now().isoformat()
                redis_client.hset(presence_key, mapping={"status": "online", "last_seen": now})
                redis_client.expire(presence_key, 60 * 60 * 24 * 7)
        except Exception:
            return

    @database_sync_to_async
    def mark_presence_disconnected(self):
        try:
            redis_client = self._presence_client()
            conn_key = PRESENCE_CONNECTIONS_KEY.format(user_id=self.user.id)
            presence_key = PRESENCE_KEY.format(user_id=self.user.id)
            now = timezone.now().isoformat()

            if not redis_client.exists(conn_key):
                redis_client.hset(presence_key, mapping={"status": "offline", "last_seen": now})
                redis_client.expire(presence_key, 60 * 60 * 24 * 7)
                return {"user_id": self.user.id, "status": "offline", "last_seen": now}

            remaining = redis_client.decr(conn_key)
            if remaining <= 0:
                redis_client.delete(conn_key)
                redis_client.hset(presence_key, mapping={"status": "offline", "last_seen": now})
                redis_client.expire(presence_key, 60 * 60 * 24 * 7)
                return {"user_id": self.user.id, "status": "offline", "last_seen": now}

            redis_client.expire(conn_key, 300)
            return None
        except Exception:
            return None

    @database_sync_to_async
    def update_presence_status(self, status):
        try:
            redis_client = self._presence_client()
            now = timezone.now().isoformat()
            conn_key = PRESENCE_CONNECTIONS_KEY.format(user_id=self.user.id)
            presence_key = PRESENCE_KEY.format(user_id=self.user.id)

            if status == "offline":
                redis_client.delete(conn_key)
                redis_client.hset(presence_key, mapping={"status": "offline", "last_seen": now})
                redis_client.expire(presence_key, 60 * 60 * 24 * 7)
                return {"user_id": self.user.id, "status": "offline", "last_seen": now}

            if not redis_client.exists(conn_key):
                redis_client.set(conn_key, 1, ex=300)
            else:
                redis_client.expire(conn_key, 300)

            mapping = {"status": status}
            if status == "online":
                mapping["last_seen"] = now

            redis_client.hset(presence_key, mapping=mapping)
            redis_client.expire(presence_key, 60 * 60 * 24 * 7)
            row = redis_client.hgetall(presence_key)
            return {
                "user_id": self.user.id,
                "status": (row.get("status") or status),
                "last_seen": row.get("last_seen") or now,
            }
        except Exception:
            return None

    # KEEP THESE FUNCTIONS (not used now, but not removed for safety)
    @database_sync_to_async
    def persist_send(self, payload):
        room = ChatRoom.objects.get(room_key=payload["room_key"])
        reply_to_ref = payload.get("reply_to_id")
        reply_to_msg = None

        created_at = timezone.now()
        if payload.get("created_at"):
            try:
                created_at = datetime.fromisoformat(payload["created_at"])
                if timezone.is_naive(created_at):
                    created_at = timezone.make_aware(created_at)
            except Exception:
                created_at = timezone.now()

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

        ChatMessage.objects.get_or_create(
            redis_id=payload["id"],
            room=room,
            defaults={
                "sender_id": payload["sender_id"],
                "message": payload.get("message", ""),
                "message_type": payload.get("message_type", "text"),
                "reply_to": reply_to_msg,
                "is_forwarded": bool(payload.get("is_forwarded")),
                "created_at": created_at
            }
        )

    @database_sync_to_async
    def persist_edit(self, payload):
        ChatMessage.objects.filter(
            Q(redis_id=payload["id"]) | Q(id=payload["id"]),
            room__room_key=payload["room_key"],
        ).update(
            message=payload["message"],
            is_edited=True,
            edited_at=timezone.now(),
        )

    @database_sync_to_async
    def persist_delete(self, payload):
        msg_qs = ChatMessage.objects.filter(
            Q(redis_id=payload["id"]) | Q(id=payload["id"]),
            room__room_key=payload["room_key"],
        )
        msg_qs.update(
            is_deleted=True,
            deleted_at=timezone.now(),
        )
        PinnedMessage.objects.filter(
            Q(message__redis_id=payload["id"]) | Q(message_id=payload["id"]),
            room__room_key=payload["room_key"],
        ).delete()



    @database_sync_to_async
    def get_last_messages(self, limit=50, before_id=None):
        room = ChatRoom.objects.get(room_key=self.room_key)
        clear_at = (
            ChatClearHistory.objects.filter(room=room, user=self.user)
            .values_list("cleared_at", flat=True)
            .first()
        )

        qs = (
            ChatMessage.objects.filter(room=room,is_archived=False,)
            .select_related("sender", "reply_to", "reply_to__sender")
            .prefetch_related("attachments", "reply_to__attachments")
            .order_by("-id")
        )

        if clear_at:
            qs = qs.filter(created_at__gt=clear_at)

        if before_id is not None:
            try:
                before_id = int(before_id)
            except (TypeError, ValueError):
                before_id = None

        if before_id is not None:
            qs = qs.filter(id__lt=before_id)

        qs = qs[:limit]

        results = []
        for msg in reversed(qs):
            sender_name = (
                msg.sender.get_full_name().strip()
                or msg.sender.first_name
                or getattr(msg.sender, "username", "User")
            )
            stable_id = msg.redis_id if msg.redis_id else msg.id
            reply_payload = None

            if msg.reply_to:
                reply_preview = "Attachment"
                if msg.reply_to.is_deleted:
                    reply_preview = "Original message unavailable"
                elif msg.reply_to.message:
                    reply_preview = msg.reply_to.message.strip()[:120]
                elif msg.reply_to.attachments.exists():
                    reply_preview = "Attachment"

                reply_payload = {
                    "id": msg.reply_to.redis_id if msg.reply_to.redis_id else msg.reply_to.id,
                    "sender": (
                        msg.reply_to.sender.get_full_name().strip()
                        or msg.reply_to.sender.first_name
                        or getattr(msg.reply_to.sender, "username", "User")
                    ),
                    "preview": reply_preview,
                    "is_deleted": bool(msg.reply_to.is_deleted),
                }

            # MODIFIED: Include status fields in history
            results.append({
                "id": stable_id,
                "redis_id": msg.redis_id,

                "sender": sender_name,
                "sender_id": msg.sender_id,
                "message": msg.message if not msg.is_deleted else "",
                "message_type": getattr(msg, 'message_type', 'text'),
                "reply": reply_payload,
                "is_forwarded": bool(getattr(msg, "is_forwarded", False)),
                "edited": msg.is_edited,
                "is_deleted": msg.is_deleted,
                "created_at": msg.created_at.isoformat(),
                "time": timezone.localtime(msg.created_at).strftime("%H:%M"),
                "is_me": msg.sender_id == self.user.id,
                
                # MODIFIED: Add status fields
                "is_delivered": getattr(msg, 'is_delivered', False),
                "delivered_at": msg.delivered_at.isoformat() if getattr(msg, 'delivered_at', None) else None,
                "is_seen": getattr(msg, 'is_seen', False),
                "seen_at": msg.seen_at.isoformat() if getattr(msg, 'seen_at', None) else None,
            })

        return results
