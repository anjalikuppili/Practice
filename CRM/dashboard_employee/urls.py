from django.urls import path
from . import views
from .views import dashboard


urlpatterns = [
    path('dashboard/', views.dashboard, name='admin_dashboard'),
    path('emp_dashboard/', views.emp_dashboard, name='employee_dashboard'),

    path('emp_attendance/', views.emp_attendance, name='emp_attendance'),
    path("download-attendance/", views.download_attendance, name="download_attendance"), 
    
    path('attendance-details/', views.detailsview, name='detailsview'),
 

]
