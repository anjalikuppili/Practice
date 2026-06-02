from django.db.models.signals import post_save
from django.dispatch import receiver
from tasks.models import Task
from .models import UserNotification

from .utils import notify_user

@receiver(post_save, sender=Task)
def create_task_notification(sender, instance, created, **kwargs):
    if created and instance.assigned_to:
        notify_user(
            user=instance.assigned_to,
            message=f"You have been assigned a new task: {instance.task_title}",
            category="task",
            task=instance,
            send_push=True
        )

