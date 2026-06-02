from django.urls import path
from . import views
 
 
urlpatterns = [
    path('leads/', views.leads, name='leads'),
    path('leads/add/', views.add_lead, name='add_lead'),
    path('update-lead-status/<int:lead_id>/', views.update_lead_status, name='update_lead_status'),
    path('update-lead-project/<int:lead_id>/', views.update_lead_project, name='update_lead_project'),
    path("leads/delete/<int:id>/", views.delete_lead, name="delete_lead"),
    path("invoice/delete/<int:invoice_id>/", views.delete_invoice, name="delete_invoice"),
   
 
 
    #telecaller urls
    path('assign-lead/<int:pk>/', views.assign_lead, name='assign_lead'),
    path('create-lead/', views.create_lead, name='create_lead'),
    path('tele-caller-leads/', views.leads, name='telecaller-leads'),
    path("telecaller-dashboard/", views.telecaller_dashboard, name="telecaller_dashboard"), 
    path('leads-report/', views.leads_report, name='telecaller_leads_report'),
 
    #invoice and dashboard urls
    path('invoices/', views.invoice_list, name='invoices'),      
    path('add-invoice/', views.add_invoice, name='add_invoice'),  
    path("dashboard-data-api/", views.dashboard_data_api, name="dashboard_data_api"),
    path("update-lead-field/", views.update_lead_field, name="update_lead_field"),
   
    path('edit-invoice/<int:id>/', views.edit_invoice, name='edit_invoice'),
   #admin urls
    path('admin-all-leads/',views.leads,name='Leads'),
    path('admin-leads-report/',views.leads_report,name='Leads Report'),
   
    path('admin-invoice-list/',views.invoice_list,name='Invoice List'),
    path('clientdetails/<int:lead_id>/', views.client_details, name='client_details'),
    path("update-lead-status/<int:lead_id>/", views.update_lead_status, name="update_lead_status"),
    path("invoice/pdf/<int:id>/", views.invoice_pdf, name="invoice_pdf"),
    path("api/get-lead/<int:lead_id>/", views.api_get_lead, name="api_get_lead"),
    path("exam-results/", views.exam_results_table, name="exam_results"),
   
   
 
 
 
]
 
 