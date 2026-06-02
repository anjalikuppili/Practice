import os
from celery import Celery
from celery.schedules import crontab


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "CRM.settings")

app = Celery("CRM")

app.config_from_object("django.conf:settings", namespace="CELERY")

app.autodiscover_tasks()

app.conf.beat_schedule = {
    "archive-old-messages-daily": {
        "task": "employee_chat.tasks.archive_old_messages_task",
        "schedule": crontab(hour=3, minute=0),
    },
    "refresh-dashboard-api-data": {
        "task": "dashboard_employee.tasks.refresh_dashboard_api_data",
        "schedule": 60.0,
    },
}