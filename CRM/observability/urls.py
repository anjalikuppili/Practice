from django.urls import path
from .views import (
    system_status,
    performance_dashboard,
    redis_dashboard,
    celery_dashboard,
    errors_dashboard,
    database_dashboard,
    ops_timeline_dashboard,
)

urlpatterns = [
    path("api/system-status/", system_status, name="system_status"),
    path("performance/", performance_dashboard, name="performance_dashboard"),
    path("redis/", redis_dashboard, name="redis_dashboard"),
    path("celery/", celery_dashboard, name="celery_dashboard"),
    path("errors/", errors_dashboard, name="errors_dashboard"),
    path("database/", database_dashboard, name="database_dashboard"),
    path("timeline/", ops_timeline_dashboard, name="ops_timeline_dashboard"),
]