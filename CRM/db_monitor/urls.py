from django.urls import path
from . import views

app_name = 'db_monitor'

urlpatterns = [
    path('db-monitor/',      views.dashboard,    name='dashboard'),
    path('db-monitor/api/',  views.api_metrics,  name='api_metrics'),
    path('system-monitor/',      views.system_monitor_page, name='system_monitor'),
    path('system-monitor/api/',  views.system_monitor_api,  name='system_monitor_api'),
 
]