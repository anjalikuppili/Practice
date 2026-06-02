from django.apps import AppConfig


class DbMonitorConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'db_monitor'
    verbose_name = 'Database Monitor'

