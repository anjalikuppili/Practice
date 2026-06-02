# notifications/models.py
from django.db import models
from django.conf import settings 
from tasks.models import Task
from tasks.models import TraineeTask
from tasks.models import TelecallerTask

class UserNotification(models.Model):    
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,related_name="notifications",db_index=True,)
    task = models.ForeignKey(Task,on_delete=models.CASCADE,related_name='notifications',null=True,blank=True,)
    #trainee
    trainee_task = models.ForeignKey(TraineeTask, on_delete=models.CASCADE,related_name='notifications',null=True,blank=True,)
    #telecaller
    telecaller_task = models.ForeignKey(TelecallerTask, on_delete=models.CASCADE, related_name='notifications',null=True,blank=True,)
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    url = models.CharField(max_length=500, blank=True, null=True)   # NEW
    category = models.CharField(max_length=50, blank=True, null=True)
    object_id = models.IntegerField(blank=True, null=True)


    class Meta:
        indexes = [
            models.Index(fields=["user", "is_read"]),
        ]

    def __str__(self):

        if self.task:
            return f"{self.task.task_title} - {self.message}"
        return self.message
    
class DeviceToken(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="device_tokens")
    token = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} - {self.token[:10]}..."
