from django.utils import timezone
from datetime import timedelta
from django.db import transaction
from django.conf import settings
from celery import shared_task
from .models import ChatMessage


BATCH_SIZE = 5000


def archive_old_messages(dry_run=False):
    """
    Archives messages older than CHAT_RETENTION_DAYS.
    Controlled entirely from settings.py
    """

    # 🔹 Read retention from settings
    retention_days = getattr(settings, "CHAT_RETENTION_DAYS", 180)

    cutoff = timezone.now() - timedelta(days=retention_days)

    qs = ChatMessage.objects.filter(
        created_at__lt=cutoff,
        is_archived=False,
        is_deleted=False,
        was_ever_pinned=False,
    ).order_by("id")

    total = qs.count()

    if dry_run:
        return {
            "would_archive": total,
            "cutoff": cutoff,
            "retention_days": retention_days,
        }

    archived_count = 0

    while True:
        batch_ids = list(qs.values_list("id", flat=True)[:BATCH_SIZE])
        if not batch_ids:
            break

        with transaction.atomic():
            updated = ChatMessage.objects.filter(id__in=batch_ids).update(
                is_archived=True,
                archived_at=timezone.now(),
            )
            archived_count += updated

    return {
        "archived": archived_count,
        "cutoff": cutoff,
        "retention_days": retention_days,
    }


@shared_task
def archive_old_messages_task():
    """
    Celery task wrapper.
    Runs daily via Celery Beat.
    """
    return archive_old_messages(dry_run=False)