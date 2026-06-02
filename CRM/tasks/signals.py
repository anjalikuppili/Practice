from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Task
from notifications.models import UserNotification


@receiver(post_save, sender=Task)
def create_task_notification(sender, instance, created, **kwargs):
    if created:
        UserNotification.objects.create(
            user=instance.employee,
            task=instance,
            message=f"You have been assigned a new task: {instance.task_title}",
            category="task",
            object_id=instance.id
        )
