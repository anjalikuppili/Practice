 
from django.urls import path
from . import views
 
urlpatterns = [
    path('appliedleaves/', views.applied_view, name='appliedleaves'),
    path(
        "year-end-carry-forward/",
        views.year_end_leave_ui,
        name="year_end_carry_forward"
    ),
    path("leave/<int:leave_id>/cancel/", views.cancel_leave, name="cancel_leave"),
 
    path("api/leave-requests/<int:leave_id>/process_leave/", views.process_leave, name="process_leave"),
   
 
    path("emp-applied-leaves/", views.applied_view, name="leave_overview"),
    path("telecaller-apply-leave/", views.add_leave, name="apply_leave"),
    path("emp-apply-leave/", views.add_leave, name="apply_leave"),
    path("emp_show_leave_summary/", views.show_leave_summary, name="emp_show_leave_summary"),


    #traine urls
    path("trainee-leave-overview/", views.applied_view, name="trainee_leave_overview"),
    path("apply-trainee-leave/", views.add_leave, name="apply_trainee_leave"),
    path('telecaller_show_leave_summary/', views.show_leave_summary, name='telecaller_show_leave_summary'),
    path('trainee_show_leave_summary/', views.show_leave_summary, name='trainee_show_leave_summary'),

    path("get_filtered_attendance/", views.get_filtered_attendance, name="get_filtered_attendance"),
    path("admin_show_leave_summary/", views.show_leave_summary, name="show_leave_summary"),

    #telecaller urls
    path("telecaller-applied-leaves/", views.applied_view, name="telecaller_leave_overview"),

 
 
   
   
]
 