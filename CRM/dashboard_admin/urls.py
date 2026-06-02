# ============================================================
#  urls.py — Analytics App
#  Changes:
#    - Fixed: name="user analytics " → name="user_analytics"
#    - Added: live_users JSON endpoint for real-time polling
# ============================================================

from django.urls import path
from . import views

urlpatterns = [
   

    # ── Analytics: main page ────────────────────────────────
    path('user-analytics/', views.user_analytics, name='user_analytics'),

    # ── Analytics: live users JSON endpoint (polled every 30s)
    # Returns: [{ name, role, since }] — no sensitive data
    path('user-analytics/live/', views.live_users, name='live_users'),
]