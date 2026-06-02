"""
URL configuration for CRM project.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from django.http import HttpResponse
from django.contrib.staticfiles import finders
from django.views.decorators.cache import never_cache


#  Firebase Service Worker must NOT be served via redirect
@never_cache
def firebase_messaging_sw(request):
    sw_path = finders.find("firebase-messaging-sw.js")

    if not sw_path:
        return HttpResponse(
            "// firebase-messaging-sw.js not found in static files",
            content_type="application/javascript",
            status=404
        )

    with open(sw_path, "r", encoding="utf-8") as f:
        return HttpResponse(f.read(), content_type="application/javascript")


urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('loginapp.urls')),
    path('', include('dashboard_base.urls')),
    path('', include('dashboard_employee.urls')),
    path('', include('dashboard_admin.urls')),
    path('', include('add_employee.urls')),
    path('', include('leaves.urls')),
    path('', include('tasks.urls')),
    path('', include('payroll.urls')),
    path('', include('reports.urls')),
    path('notifications/', include("notifications.urls")),
    path('', include('leads.urls')),
    path('', include('support_ticket.urls')),
    path('', include('client.urls')),
    path('', include('trainee.urls')),

    # Must be direct file, NOT RedirectView
    path("firebase-messaging-sw.js", firebase_messaging_sw, name="firebase-sw"),

    path('', include('leave_summary.urls')),
    path('', include('etimeoffice.urls')),
    path('', include('guest_login.urls')),
    path('', include('liveshare.urls')),
    path('', include('employee_chat.urls')),
    path('', include("media_manager.urls")),
    path('', include('db_monitor.urls')),
    path('observability/', include('observability.urls')),
    path("learn/python/", include("pylearn_module.urls", namespace="pylearn")),



]


if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
