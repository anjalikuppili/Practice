from django.db import models
from django.conf import settings
from django.utils import timezone


class ChatRoom(models.Model):
    ROOM_TYPE_CHOICES = (
        ("group", "Group"),
        ("private", "Private"),
    )

    room_key = models.CharField(max_length=255, unique=True)
    room_type = models.CharField(max_length=20, choices=ROOM_TYPE_CHOICES)

    # For group room
    name = models.CharField(max_length=255, blank=True, null=True)
    icon = models.ImageField(upload_to="chat_group_icons/", blank=True, null=True)

    # For private room participants
    user1 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chatroom_user1",
        null=True,
        blank=True,
    )
    user2 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chatroom_user2",
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_chat_rooms",
        null=True,
        blank=True,
    )

    class Meta:
        indexes = [
            models.Index(fields=["room_key"]),
            models.Index(fields=["room_type"]),
        ]

    def __str__(self):
        return f"{self.room_type} - {self.room_key}"


# ✅ NEW TABLE: MEMBERS OF GROUP
class ChatRoomMember(models.Model):
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    is_admin = models.BooleanField(default=False)

    joined_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        unique_together = ("room", "user")
        indexes = [
            models.Index(fields=["room"]),
            models.Index(fields=["user"]),
        ]

    def __str__(self):
        return f"{self.user} in {self.room.room_key}"


class ChatMessage(models.Model):
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    message = models.TextField(blank=True, null=True)
    # message_type: 'text' | 'code' | 'file'
    message_type = models.CharField(max_length=20, default="text")
    reply_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replies",
    )
    is_forwarded = models.BooleanField(default=False)
    redis_id = models.BigIntegerField(unique=True, db_index=True)

    is_edited = models.BooleanField(default=False)
    edited_at = models.DateTimeField(blank=True, null=True)

    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(blank=True, null=True)

    # MODIFIED: Message status fields (for private chat only)
    is_delivered = models.BooleanField(default=False)
    delivered_at = models.DateTimeField(blank=True, null=True)
    
    is_seen = models.BooleanField(default=False)
    seen_at = models.DateTimeField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    archived_at = models.DateTimeField(blank=True, null=True)

    # Permanent retention protection
    was_ever_pinned = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["room", "created_at"]),
            models.Index(fields=["room", "id"]),
            models.Index(fields=["sender"]),
            models.Index(fields=["is_delivered"]),  # MODIFIED: Index for status queries
            models.Index(fields=["is_seen"]),  # MODIFIED: Index for status queries
            models.Index(fields=["room", "is_archived", "created_at"]),
            models.Index(fields=["room", "is_archived", "id"]),
        ]

    def __str__(self):
        return f"{self.sender} ({self.room.room_key})"


class ChatAttachment(models.Model):
    message = models.ForeignKey(ChatMessage, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="chat_files/")
    original_name = models.CharField(max_length=255, blank=True, null=True)

    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["uploaded_at"]),
        ]

    def __str__(self):
        return self.original_name or str(self.file)


class ChatClearHistory(models.Model):
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name="clear_histories")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_clear_histories")
    cleared_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        unique_together = ("room", "user")
        indexes = [
            models.Index(fields=["room", "user"]),
            models.Index(fields=["user", "cleared_at"]),
        ]

    def __str__(self):
        return f"{self.user_id} cleared {self.room.room_key} at {self.cleared_at}"


class MuteChat(models.Model):
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name="mute_settings")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="muted_chats")
    muted_until = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("room", "user")
        indexes = [
            models.Index(fields=["user", "muted_until"]),
            models.Index(fields=["room", "user"]),
        ]

    def __str__(self):
        return f"{self.user_id} muted {self.room.room_key}"


class PinnedChat(models.Model):
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name="pin_settings")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pinned_chats")
    pinned_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = ("room", "user")
        indexes = [
            models.Index(fields=["user", "pinned_at"]),
            models.Index(fields=["room", "user"]),
            models.Index(fields=["room", "pinned_at"]),
        ]

    def __str__(self):
        return f"{self.user_id} pinned {self.room.room_key}"


class PinnedMessage(models.Model):
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name="pinned_messages")
    message = models.ForeignKey(ChatMessage, on_delete=models.CASCADE, related_name="pin_records")
    pinned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="message_pins",
    )
    pinned_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        unique_together = ("room", "message")
        indexes = [
            models.Index(fields=["room", "pinned_at"]),
            models.Index(fields=["room", "message"]),
        ]

    def __str__(self):
        return f"{self.room.room_key} pinned message {self.message_id}"


