from django.urls import path
from . import views
 
urlpatterns = [
    path('add_employee/', views.add_employee, name='add_employee'),
    #departments
    path('department/', views.department, name='department'),
    path('set_weekoff/', views.set_weekoff, name='set_weekoff'),
    path("profile/update-image/",views.update_profile_image,name="update_profile_image"),

    path("delete-holiday/", views.delete_holiday, name="delete_holiday"),
    path('employee/search-api/', views.employee_search_api, name='employee_search_api'),

 
   
    path('departments/', views.department_list, name='department_list'),


    path('departments/add/', views.add_department, name='add_department'),
    path('departments/edit/<int:pk>/', views.edit_department, name='edit_department'),
    path('departments/delete/<int:pk>/', views.delete_department, name='delete_department'),
    path('leaves/', views.leaveconfiguration_view, name='leaveconfiguration'),
    path('leaves/edit/<int:id>/', views.leaveconfiguration_edit, name='leaveconfiguration_edit'),
    path('leaves/delete/<int:id>/', views.delete_leave, name='delete_leave'),
    #designations
    path('designations/', views.get_designations, name='get_designations'),
    path("delete-designation/<int:id>/", views.delete_designation, name="delete_designation"),

    # path('designation/', views.designation, name='designation'),
    path('shifts/', views.shifts, name='shifts'),
    path('shifts/operations/', views.shifts_operations, name='shifts_operations'),
    
    path('employees/', views.employee_overall_list, name='employee_overall_list'),
    path('employee/<int:employee_id>/details/', views.employee_details, name='employee_details'),
   
    path('employee/<int:employee_id>/view/', views.employee_details_page, name='employee_details_page'),

    path('employee/<int:employee_id>/details/', views.employee_details, name='employee_details'),

    #dropdown urls
    path('api/employee/dropdowns/', views.employee_dropdowns, name='employee_dropdowns'),
    path('api/employee/<int:employee_id>/dropdowns/', views.employee_dropdowns, name='employee_dropdowns_for_employee'),

    path('employee/<int:employee_id>/update/', views.update_employee, name='update_employee'),
    path('add-designation/', views.add_designation, name='add_designation'),
    path('edit-designation/<int:id>/', views.edit_designation, name='edit_designation'),
    path('employee/<int:employee_id>/delete/', views.delete_employee, name='delete_employee'),
    path('employee_attendances/',views.employee_attendances, name='employee_attendances'),
    path('holidays/', views.get_holidays, name='get_holidays'),
    path('emp-holiday/', views.get_holidays, name='get_holidays'),
    path('update/', views.update_holiday, name='update_holiday'),
    path('employee/<int:emp_id>/reset-password/',views.employee_password_reset,name='employee_password_reset'),

    #manager urls
    path('overall-employee-list/', views.employee_overall_list, name='overall_employee_list'),
    path('employee-list/', views.employee_overall_list, name='employee_list'),
    path('personalinfo/', views.personalinfo, name='personalinfo'),
    path('tel-personalinfo/',views.personalinfo,name='tel_personlainfo'),

]
