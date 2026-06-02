from django.apps import AppConfig


class DashboardBaseConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'dashboard_base'
    def ready(self):
        import dashboard_base.signals 


        