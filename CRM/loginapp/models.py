# models.py
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
import uuid
from datetime import timedelta
from django.utils.timezone import now
from django.db import models
from django.conf import settings


class Token(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="auth_token")
    token = models.UUIDField(default=uuid.uuid4, unique=True,db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    last_seen_at = models.DateTimeField(null=True, blank=True)


    def is_expired(self):
        return now() > self.expires_at

    def __str__(self):
        return f"Token for {self.user.email}"