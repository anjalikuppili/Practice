from django.urls import path
from payroll import views

urlpatterns = [
    path('payroll/', views.payroll_list_view, name='payroll_list'),
    path('payslip/<int:employee_id>/', views.payslip_detail, name='payslip_detail'),
    path('submit-payslip/', views.submit_payslip, name='submit_payslip'),
    path('payroll/<int:employee_id>/payslip-data/', views.get_payslip_data, name='get_payslip_data'),
    path('payroll/data/<int:employee_id>/', views.get_payroll_data, name='get_payroll_data'),
    path('payroll/get-live-data/<int:employee_id>/', views.get_payslip_live_data, name='get_payslip_live_data'),
    path('employee/<int:employee_id>/details/', views.employee_details, name='employee_details'),
    path('payroll/update-section/<int:employee_id>/', views.update_payroll_section, name='update_payroll_section'),
    path("salary-status/", views.employee_salary_status, name="salary_status"),
    path("salary-status/update/<int:pk>/", views.update_salary, name="update_salary"),
    path("salary-status/download/", views.download_salary_csv, name="download_salary_csv"),

    path("payslip/manual/", views.manual_payslip_form, name="manual_payslip_form"),
    path("payslip/manual/pdf/", views.manual_payslip_pdf, name="manual_payslip_pdf"),
   


    #employee
    path('telecaller-payslip/', views.payroll_emp_list_view, name='telecaller_payslip'),
    path('employee-payslip/', views.payroll_emp_list_view, name='employee_payslip'),
    path("emp-salary-status/", views.employee_salary_status, name="salary_status"),
    #telecaller
    path("telecaller-salary-status/", views.employee_salary_status, name="salary_status"),

    #manager
    path("download-payslip/<int:payroll_id>/", views.download_payslip_pdf, name="download_payslip_pdf"),
    
    path('payroll_cuttings_view/', views.payroll_cuttings_view, name='payroll_cuttings_view_all'),
    path('payroll_cuttings_view/<int:employee_id>/', views.payroll_cuttings_view, name='payroll_cuttings_view'),


]
