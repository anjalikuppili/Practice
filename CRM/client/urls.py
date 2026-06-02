from django.urls import path
from . import views

urlpatterns = [
    path('client/', views.client, name='client'),
    path("get_experience_client/<int:client_id>/", views.get_experience_client, name="get_experience_client"),
    path("get_new_client/<int:client_id>/", views.get_new_client, name="get_new_client"),

    path('client-projects/', views.client_projects, name='client_projects'),
    path("invoice/<int:invoice_id>/approve/", views.approve_invoice, name="approve_invoice"),
    path("invoice/<int:invoice_id>/reject/", views.reject_invoice, name="reject_invoice"),
    


    #feedback
    path('submit/', views.submit_feedback, name='submit_feedback'),
    path('admin-feedback/', views.admin_feedback_list, name='admin_feedback_list'),
    path('leave_policy/', views.leave_policy, name='leave_policy'),
     
]
 
 
