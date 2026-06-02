import json
from urllib.parse import parse_qs
from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.timezone import localtime
from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.layers import get_channel_layer
from loginapp.websocket_control import GLOBAL_LOGOUT_GROUP

from .column_ops import (
    delete_column_atomic,
    insert_column_atomic,
    reorder_column_atomic,
    sanitize_options,
)
from .models import ShareLink, Sheet, SheetData, SheetHeader

VERIFIED_SHARE_TOKENS_KEY = "verified_share_tokens"
LOCK_PREFIX = "cell_lock"
ONLINE_USERS = {}  # sheet_id -> {channel_name: display_name}


def _normalize_header_name(raw_name, col_index):
    normalized = " ".join(str(raw_name or "").split())
    return normalized[:255]


def _is_valid_cell_position(sheet, row, col):
    return 0 <= row < sheet.row_count and 0 <= col < sheet.col_count


def _broadcast_sheet_group_event_sync(group_name, event):
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    async_to_sync(channel_layer.group_send)(group_name, dict(event))


class SheetConsumer(AsyncWebsocketConsumer):
    def _sheet_event(self, event_type, **payload):
        return {
            "type": event_type,
            "sheet_id": self.sheet_id,
            **payload,
        }

    async def connect(self):
        print("HEADERS:", self.scope.get("headers"))
        print("COOKIES:", self.scope.get("cookies"))
        print("USER:", self.scope.get("user"))

        self.sheet_id = int(self.scope["url_route"]["kwargs"]["sheet_id"])
        self.room_group_name = f"sheet_{self.sheet_id}"

        query_params = parse_qs(self.scope.get("query_string", b"").decode("utf-8"))
        self.share_token = (query_params.get("token") or [""])[0].strip()

        access = await self._resolve_access()
        if not access["allowed"]:
            await self.close(code=4403)
            return

        self.can_edit = access["can_edit"]
        self.display_name = access["display_name"]
        self._held_lock_keys = set()

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.channel_layer.group_add(GLOBAL_LOGOUT_GROUP, self.channel_name)
        await self.accept()

        self._register_presence()
        await self._broadcast_online_users()
        await self.send(
            text_data=json.dumps(
                self._sheet_event("access_mode", can_edit=self.can_edit)
            )
        )
    async def disconnect(self, close_code):
        await self._release_my_locks()
        self._unregister_presence()
        await self._broadcast_online_users()
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)
        await self.channel_layer.group_discard(GLOBAL_LOGOUT_GROUP, self.channel_name)


    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
        except (TypeError, ValueError, json.JSONDecodeError):
            await self._send_error("Invalid payload")
            return

        action = data.get("action")
        edit_actions = {
            "save_cell",
            "save_header",
            "save_cell_style",
            "add_row",
            "delete_row",
            "insert_column_at",
            "delete_column_at",
            "reorder_column",
            "add_column",
            "delete_column",
        }

        if action in edit_actions and not self.can_edit:
            await self.send(
                text_data=json.dumps(
                    self._sheet_event(
                        "permission_denied",
                        message="This shared sheet is view-only.",
                    )
                )
            )
            return

        try:
            if action == "lock_cell":
                await self.lock_cell(data)
                return
            if action == "unlock_cell":
                await self.unlock_cell(data)
                return
            if action == "save_cell":
                await self.save_cell(data)
                return
            if action == "save_header":
                await self.save_header(data)
                return
            if action == "save_cell_style":
                await self.save_cell_style(data)
                return
            if action == "add_row":
                await self.add_row()
                return
            if action == "delete_row":
                await self.delete_row()
                return
            if action == "insert_column_at":
                await self.insert_column_at(data)
                return
            if action == "delete_column_at":
                await self.delete_column_at(data)
                return
            if action == "reorder_column":
                await self.reorder_column(data)
                return
            if action == "add_column":
                await self.insert_column_at({"col_index": data.get("col_index"), "field_type": data.get("field_type", "text")})
                return
            if action == "delete_column":
                await self.delete_column_at({"col_index": data.get("col")})
                return
        except Sheet.DoesNotExist:
            await self._handle_missing_sheet()
            return

        await self._send_error("Unsupported action")

    async def lock_cell(self, data):
        row = data.get("row")
        col = data.get("col")
        if row is None or col is None:
            return

        key = self._lock_key(row, col)
        locked = await self._acquire_cell_lock(key)
        if locked:
            self._held_lock_keys.add(key)
            await self.channel_layer.group_send(
                self.room_group_name,
                self._sheet_event(
                    "cell_locked",
                    row=row,
                    col=col,
                    user=self.display_name,
                ),
            )

    async def unlock_cell(self, data):
        row = data.get("row")
        col = data.get("col")
        if row is None or col is None:
            return

        key = self._lock_key(row, col)
        released = await self._release_cell_lock_if_owner(key)
        if released:
            self._held_lock_keys.discard(key)
            await self.channel_layer.group_send(
                self.room_group_name,
                self._sheet_event("cell_unlocked", row=row, col=col),
            )

    async def save_cell(self, data):
        try:
            row = int(data.get("row"))
            col = int(data.get("col"))
        except (TypeError, ValueError):
            await self._send_error("Invalid row/col")
            return

        lock = await self._get_cell_lock(self._lock_key(row, col))
        if lock and lock.get("channel") != self.channel_name:
            await self._send_error(
                {
                    "code": "LOCKED",
                    "message": "Cell is locked by another user",
                }
            )
            return

        incoming_ts = data.get("updated_at")
        if await self._is_stale_cell_write(row, col, incoming_ts):
            await self._send_error("Stale update rejected")
            return

        value = data.get("value", "")
        updated_at = await self._save_cell_db(row, col, value)
        if not updated_at:
            await self._send_error("Cell out of range")
            return
        await self.channel_layer.group_send(
            self.room_group_name,
            self._sheet_event("cell_updated", row=row, col=col, value=value, updated_at=updated_at),
        )

    async def save_header(self, data):
        try:
            col = int(data.get("col"))
        except (TypeError, ValueError):
            await self._send_error("Invalid column")
            return

        name = _normalize_header_name(data.get("name", ""), col)
        saved = await self._save_header_db(col, name)
        if not saved:
            await self._send_error("Column out of range")
            return
        await self.channel_layer.group_send(
            self.room_group_name,
            self._sheet_event("header_updated", col=col, name=name),
        )

    async def save_cell_style(self, data):
        try:
            row = int(data.get("row"))
            col = int(data.get("col"))
        except (TypeError, ValueError):
            await self._send_error("Invalid row/col")
            return

        style = data.get("style") if isinstance(data.get("style"), dict) else {}
        updated_at = await self._save_cell_style_db(row, col, style)
        if not updated_at:
            await self._send_error("Cell out of range")
            return
        await self.channel_layer.group_send(
            self.room_group_name,
            self._sheet_event("cell_style_updated", row=row, col=col, style=style, updated_at=updated_at),
        )

    async def add_row(self):
        row_count = await self._add_row_db()
        if row_count is None:
            await self._handle_missing_sheet()
            return

        await self.channel_layer.group_send(
            self.room_group_name,
            self._sheet_event("row_added", row_count=row_count),
        )

    async def delete_row(self):
        result = await self._delete_row_db()
        if result.get("deleted"):
            await self._handle_missing_sheet()
            return
        if not result["ok"]:
            await self._send_error(result["error"])
            return

        await self.channel_layer.group_send(
            self.room_group_name,
            self._sheet_event("row_deleted", row_count=result["row_count"]),
        )

    async def insert_column_at(self, data):
        try:
            col_index = int(data.get("col_index"))
        except (TypeError, ValueError):
            col_index = None
        field_type = data.get("field_type", "text")
        options = sanitize_options(data.get("options"))

        result = await self._insert_column_at_db(col_index, field_type, options)
        if not result["ok"]:
            await self._send_error(result["error"])
            return

    async def delete_column_at(self, data):
        try:
            col_index = int(data.get("col_index"))
        except (TypeError, ValueError):
            await self._send_error("Invalid column index")
            return

        result = await self._delete_column_at_db(col_index)
        if not result["ok"]:
            await self._send_error(result["error"])
            return

    async def reorder_column(self, data):
        try:
            from_col = int(data.get("from"))
            to_col = int(data.get("to"))
        except (TypeError, ValueError):
            await self._send_error("Invalid columns")
            return

        result = await self._reorder_column_db(from_col, to_col)
        if not result["ok"]:
            await self._send_error(result["error"])
            return

    def _register_presence(self):
        sheet_users = ONLINE_USERS.setdefault(self.sheet_id, {})
        sheet_users[self.channel_name] = self.display_name

    def _unregister_presence(self):
        sheet_users = ONLINE_USERS.get(self.sheet_id, {})
        if self.channel_name in sheet_users:
            del sheet_users[self.channel_name]
        if not sheet_users and self.sheet_id in ONLINE_USERS:
            del ONLINE_USERS[self.sheet_id]

    async def _broadcast_online_users(self):
        names = sorted(set(ONLINE_USERS.get(self.sheet_id, {}).values()))
        await self.channel_layer.group_send(
            self.room_group_name,
            self._sheet_event("online_users", users=names),
        )

    async def _release_my_locks(self):
        keys_to_release = list(getattr(self, "_held_lock_keys", set()))
        for key in keys_to_release:
            released = await self._release_cell_lock_if_owner(key)
            if not released:
                continue
            self._held_lock_keys.discard(key)
            try:
                _, _, row, col = key.split(":", 3)
            except ValueError:
                row, col = None, None
            if row is not None and col is not None:
                await self.channel_layer.group_send(
                    self.room_group_name,
                    self._sheet_event("cell_unlocked", row=row, col=col),
                )

    async def _send_error(self, message):
        if isinstance(message, dict):
            payload = dict(message)
            payload.setdefault("message", "Action failed")
            await self.send(text_data=json.dumps(self._sheet_event("error", **payload)))
            return
        await self.send(text_data=json.dumps(self._sheet_event("error", message=message)))

    async def _handle_missing_sheet(self):
        await self.send(
            text_data=json.dumps(
                self._sheet_event(
                    "sheet_deleted",
                    message="This sheet was deleted.",
                )
            )
        )
        await self.close(code=4404)

    @database_sync_to_async
    def _resolve_access(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            return {"allowed": False, "can_edit": False, "display_name": "Guest"}

        display_name = (user.first_name or user.email or "User").strip()
        sheet = Sheet.objects.select_related("owner", "workbook").filter(id=self.sheet_id).first()
        if not sheet:
            return {"allowed": False, "can_edit": False, "display_name": display_name}

        if sheet.owner_id == user.id:
            return {"allowed": True, "can_edit": True, "display_name": display_name}

        session = self.scope.get("session")
        verified_tokens = set()
        if session:
            raw_tokens = session.get(VERIFIED_SHARE_TOKENS_KEY, [])
            if isinstance(raw_tokens, list):
                verified_tokens = {str(token) for token in raw_tokens if token}

        candidate_tokens = set(verified_tokens)
        if self.share_token:
            candidate_tokens.add(self.share_token)

        if not candidate_tokens:
            return {"allowed": False, "can_edit": False, "display_name": display_name}

        links = (
            ShareLink.objects.filter(is_active=True, token__in=candidate_tokens)
            .select_related("workbook")
            .prefetch_related("sheets")
        )

        allowed = False
        can_edit = False
        for link in links:
            if link.has_password and link.token not in verified_tokens:
                continue

            in_scope = False
            if link.workbook_id and sheet.workbook_id and link.workbook_id == sheet.workbook_id:
                in_scope = True
            elif any(shared.id == sheet.id for shared in link.sheets.all()):
                in_scope = True

            if in_scope:
                allowed = True
                can_edit = can_edit or bool(link.can_edit)

        return {"allowed": allowed, "can_edit": can_edit, "display_name": display_name}

    @database_sync_to_async
    def _save_cell_db(self, row, col, value):
        sheet = Sheet.objects.get(id=self.sheet_id)
        if not _is_valid_cell_position(sheet, row, col):
            return None
        cell, _ = SheetData.objects.update_or_create(
            sheet=sheet,
            row_index=row,
            col_index=col,
            defaults={"value": value},
        )
        return localtime(cell.updated_at).isoformat() if cell.updated_at else None

    def _lock_key(self, row, col):
        return f"{LOCK_PREFIX}:{self.sheet_id}:{row}:{col}"

    @database_sync_to_async
    def _get_cell_lock(self, key):
        return cache.get(key)

    @database_sync_to_async
    def _acquire_cell_lock(self, key):
        existing = cache.get(key)
        if existing and existing.get("channel") == self.channel_name:
            cache.set(key, existing, timeout=30)
            return True

        return cache.add(
            key,
            {
                "user": self.display_name,
                "channel": self.channel_name,
            },
            timeout=30,
        )

    @database_sync_to_async
    def _release_cell_lock_if_owner(self, key):
        lock = cache.get(key)
        if not lock or lock.get("channel") != self.channel_name:
            return False
        cache.delete(key)
        return True

    @database_sync_to_async
    def _is_stale_cell_write(self, row, col, incoming_ts):
        if not incoming_ts:
            return False

        parsed_incoming = parse_datetime(str(incoming_ts))
        if not parsed_incoming:
            return False
        if timezone.is_naive(parsed_incoming):
            parsed_incoming = timezone.make_aware(parsed_incoming, timezone.get_current_timezone())

        existing = SheetData.objects.filter(
            sheet_id=self.sheet_id,
            row_index=row,
            col_index=col,
        ).only("updated_at").first()
        if not existing or not existing.updated_at:
            return False

        existing_ts = existing.updated_at
        if timezone.is_naive(existing_ts):
            existing_ts = timezone.make_aware(existing_ts, timezone.get_current_timezone())
        delta = (existing_ts - parsed_incoming).total_seconds()
        return delta > 1.0

    @database_sync_to_async
    def _save_header_db(self, col, name):
        sheet = Sheet.objects.get(id=self.sheet_id)
        if col < 0 or col >= sheet.col_count:
            return False
        SheetHeader.objects.update_or_create(
            sheet=sheet,
            col_index=col,
            defaults={"name": name},
        )
        return True

    @database_sync_to_async
    def _save_cell_style_db(self, row, col, style):
        sheet = Sheet.objects.get(id=self.sheet_id)
        if not _is_valid_cell_position(sheet, row, col):
            return None
        cell, _ = SheetData.objects.get_or_create(
            sheet=sheet,
            row_index=row,
            col_index=col,
            defaults={"value": ""},
        )
        cell.style = style
        cell.save(update_fields=["style", "updated_at"])
        return localtime(cell.updated_at).isoformat() if cell.updated_at else None

    @database_sync_to_async
    def _add_row_db(self):
        sheet = Sheet.objects.filter(id=self.sheet_id).first()
        if not sheet:
            return None

        new_row = sheet.row_count
        sheet.row_count += 1
        sheet.save(update_fields=["row_count"])

        bug_id = f"BUG-{sheet.id}-{new_row + 1}"
        bug_cell, _ = SheetData.objects.update_or_create(
            sheet=sheet,
            row_index=new_row,
            col_index=0,
            defaults={"value": bug_id},
        )
        async_to_sync(self.channel_layer.group_send)(
            self.room_group_name,
            {
                "type": "cell_updated",
                "sheet_id": self.sheet_id,
                "row": new_row,
                "col": 0,
                "value": bug_id,
                "updated_at": localtime(bug_cell.updated_at).isoformat() if bug_cell.updated_at else None,
            },
        )
        return sheet.row_count

    @database_sync_to_async
    def _delete_row_db(self):
        sheet = Sheet.objects.filter(id=self.sheet_id).first()
        if not sheet:
            return {"ok": False, "deleted": True, "error": "Sheet no longer exists"}
        if sheet.row_count <= 1:
            return {"ok": False, "row_count": sheet.row_count, "error": "Cannot delete last row"}

        last_row = sheet.row_count - 1
        SheetData.objects.filter(sheet=sheet, row_index=last_row).delete()
        sheet.row_count -= 1
        sheet.save(update_fields=["row_count"])
        return {"ok": True, "row_count": sheet.row_count}

    @database_sync_to_async
    def _insert_column_at_db(self, col_index, field_type, options):
        return insert_column_atomic(
            self.sheet_id,
            col_index,
            field_type,
            options,
            on_commit=lambda payload: _broadcast_sheet_group_event_sync(
                self.room_group_name,
                {
                    "type": "column_inserted",
                    "sheet_id": self.sheet_id,
                    "col_index": payload["col_index"],
                    "col_count": payload["col_count"],
                },
            ),
        )

    @database_sync_to_async
    def _delete_column_at_db(self, col_index):
        return delete_column_atomic(
            self.sheet_id,
            col_index,
            on_commit=lambda payload: _broadcast_sheet_group_event_sync(
                self.room_group_name,
                {
                    "type": "column_deleted",
                    "sheet_id": self.sheet_id,
                    "col_index": payload["col_index"],
                    "col_count": payload["col_count"],
                },
            ),
        )

    @database_sync_to_async
    def _reorder_column_db(self, from_col, to_col):
        return reorder_column_atomic(
            self.sheet_id,
            from_col,
            to_col,
            on_commit=lambda payload: _broadcast_sheet_group_event_sync(
                self.room_group_name,
                {
                    "type": "column_reordered",
                    "sheet_id": self.sheet_id,
                    "from": payload["from"],
                    "to": payload["to"],
                },
            ),
        )

    async def cell_updated(self, event):
        await self.send(text_data=json.dumps(event))

    async def header_updated(self, event):
        await self.send(text_data=json.dumps(event))

    async def cell_style_updated(self, event):
        await self.send(text_data=json.dumps(event))

    async def row_added(self, event):
        await self.send(text_data=json.dumps(event))

    async def row_deleted(self, event):
        await self.send(text_data=json.dumps(event))

    async def column_inserted(self, event):
        await self.send(text_data=json.dumps(event))

    async def column_deleted(self, event):
        await self.send(text_data=json.dumps(event))

    async def column_reordered(self, event):
        await self.send(text_data=json.dumps(event))

    async def cell_locked(self, event):
        await self.send(text_data=json.dumps(event))

    async def cell_unlocked(self, event):
        await self.send(text_data=json.dumps(event))

    async def online_users(self, event):
        await self.send(text_data=json.dumps(event))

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
