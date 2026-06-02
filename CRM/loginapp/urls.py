from django.urls import path
from .views import update_activity,login_view,logout_view,logout_all_users
 
urlpatterns = [
    path("update-activity/", update_activity, name="update_activity"),
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('logout-all/', logout_all_users, name='logout_all_users'),
]   