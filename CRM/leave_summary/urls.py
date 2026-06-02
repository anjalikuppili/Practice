from django.urls import path
from . import views

urlpatterns = [
    path('telecaller-leave-details/', views.leave_summary_view, name='leave_summary'),
    path('employee-leave-details/', views.leave_summary_view, name='leave_summary'),
    path('trainee-leave-details/', views.leave_summary_view, name='leave_summary'),
  
    
]




