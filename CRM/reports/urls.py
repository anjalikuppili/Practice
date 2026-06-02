from django.urls import path
from . import views
 
urlpatterns = [
    #  Unified Reports (Attendance + Payslip)
    path("reports/", views.reports, name="reports"),
    
 
    #  Attendance
    path("get-filtered-attendance/", views.get_filtered_attendance, name="get_filtered_attendance"),  
 
    #  Payslip
    path("payslip-view/", views.payslip_view, name="payslip_view"), 
    #path("download-payslip/", views.download_payslip, name="download_payslip"),  
    path("payslip/<int:employee_id>/", views.payslip_view, name="employee_payslip"),
    path("get-filtered-attendance/", views.get_filtered_attendance, name="get_filtered_attendance"),
    path("download-attendance-pdf/", views.download_attendance_pdf, name="download_attendance_pdf"),
 
    path("filter-attendance/",views.reports,name="admin_reports"),
    path("download-payslip/", views.download_payslip, name="download_payslip"),
]
 
 