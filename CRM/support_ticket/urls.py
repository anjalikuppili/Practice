from django.urls import path
from . import views

urlpatterns = [
    # Main Support Tickets
    path('support-ticket/', views.ticket_list, name='ticket_list'),
    path('create/', views.create_ticket, name='create_ticket'),
    path('summary/<int:ticket_id>/', views.ticket_summary, name='ticket_summary'),
    path('update_ticket_status/<int:ticket_id>/', views.update_ticket_status, name='update_ticket_status'),

    # Telecaller-specific ticket list (same view, different URL)
    path('telecaller-support-ticket/', views.ticket_list, name='telecaller_ticket_list'),
    path('trainee-support-ticket/', views.ticket_list, name='trainee_ticket_list'),

    #admin urls
    path('admin-support-ticket/',views.ticket_list,name='Support Ticket'),
    path('employee-support-ticket/',views.ticket_list,name='emp_support_ticket'),
    path('tickets/<int:ticket_id>/', views.ticket_detail, name='ticket_detail'),
    path("ticket/<int:ticket_id>/assign/",views.update_ticket_assignment,name="update_ticket_assignment"),
]
