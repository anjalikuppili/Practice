from django.conf import settings
 
def menu_items_context(request):
    # Return empty list if user is not authenticated
    if not request.user.is_authenticated:
        return {'menu_items': []}
 
    # Safely get user role (default to None)
    role = getattr(request.user, 'role', None)
 
    # Role-based menu structure with fixed image paths
    ROLE_MENU_MAPPING = {
        'admin': [
            {"name": "Dashboard", "url": "/dashboard", "icon": "img/dashboard.png"},

            {
                "name": "Employees",
                "icon": "img/employee.png",
                "submenu": [
                    
                    {"name": "Shifts", "url": "/shifts"},
                    {"name": "Attendance", "url": "/employee_attendances"},
                    {"name": "Designation", "url": "/designations"},
                    {"name": "Departments", "url": "/departments"}, 
                    
                    {"name": "Employee List", "url": "/employees"},
                    {"name": "Add Employee", "url": "/add_employee"},
                    {"name": "Holidays Configuration", "url": "/holidays"},
                   
                ],
            },
            {
                "name":"leaves",
                "icon":"img/leaves.png",
                "submenu":[
                    {"name": "Leave Details", "url": "/appliedleaves"},
                    {'name':'Absence Summary','url':"/admin_show_leave_summary"},
                    {'name': "year end leave carry forward",'url':'/year-end-carry-forward'}
                ]
            },


            {
                "name": "Task",
                "icon": "img/tasks.png",
                "submenu": [
                    
                    {"name": "Trainee Tasks", "url": "/add-trainee-task"},
                    {"name": "Telecaller Tasks","url": "/telecaller-tasks"},
                    {"name": "Employee Tasks", "url": "/tasks"},

                    
                    {"name": "Projects Overview", "url": "/projects"},
                    {"name": "Task Closing Report","url": "/admin-leads-project-closing-report"},
                ],
            },
            {
                "name": "Payroll",
                "icon": "img/payroll.png",
                "submenu": [
                    {"name": "Payslip", "url": "/payroll"},
                    {"name": "Employee Salary Details", "url": "/salary-status"},
                    {"name": "Manual Payslip", "url": "/payslip/manual/"},
                    {"name": "Payroll Cuttings", "url": "/payroll_cuttings_view"},
                ],
            },
            {"name": "Reports", "url": "/filter-attendance", "icon": "img/reports.png"},
            {"name": "Leads", "url": "/admin-all-leads", "icon": "img/all-leads.png"},
            {"name": "Leads Report", "url": "/leads-report", "icon": "img/leads-report.png"},
            {"name": "Support Ticket", "url": "/admin-support-ticket", "icon": "img/support-ticket.png"},
            {"name": "Invoice List", "url": "/admin-invoice-list", "icon": "img/invoice-list.png"},
            {"name": "Inout Data", "url": "/admin-inout-data", "icon": "img/all-leads.png"},
            {"name":"User Analytics","url":"/user-analytics","icon":"img/reports.png"},
            {"name": "Bug sheeet","icon": "img/leads.png","url":"/admin-liveshare-sheets/"},
            {'name':'Chat','icon':'img/chat.png','url':'/group_chat'},
            {'name':'Media Manager','icon':'img/chat.png','url':'/media-manager'},
            {'name':'DB-Monitor','icon':'img/chat.png','url':'/db-monitor'},
            {"name": "Observability", "icon": "img/chat.png", "url": "/observability/api/system-status/"},
            {"name": "System Monitor", "icon": "img/chat.png", "url": "/system-monitor"},
            {'name' :"Feedback", "icon": "img/leads.png", "url": "/admin-feedback"},
            {'name':'Under development','icon':'img/chat.png','url':'/guest-home'},
            
        ],
 
        'employee': [
            {"name": "Dashboard", "url": "/emp_dashboard", "icon": "img/dashboard.png"},
            {
                "name": "Employees", 
                "icon": "img/employee.png",
               
                "submenu": [
                        {"name": "Attendance", "url": "/employee_attendances"},
                        {"name": "Personal Info", "url": "/personalinfo"},
                        {"name": "Employees List", "url": "/employee-list"},
                        {"name": "Holiday Configuration", "url": "/emp-holiday"},
                    ],
             
            },
            {"name": "Task", "icon": "img/tasks.png", "url": "/emp-list-task"},
            {"name": "Materials", 'icon':'img/leaves.png','url':'/materials'},

            {
                "name": "Leaves",
                "icon": "img/leaves.png",
                "submenu": [
                    {"name": "Apply Leave", "url": "/emp-apply-leave"},
                    {"name": "Leave Details", "url": "/emp-applied-leaves"},
                    
                    {'name':"Monthly Dashboard",'url':'/emp_show_leave_summary'},
                    {"name": "Absence Summary", "url": "/employee-leave-details"},
                ],
            },
            {
                "name": "Assigned leads",
                "icon": "img/leaves.png",
                "url": "/client-projects"
              
            },
 
            
            {
                "name": "Payroll",
                "icon": "img/payroll.png",
                "submenu": [
                    {"name": "Payslip", "url": "/employee-payslip"},
                    {"name": "Salary Details", "url": "/emp-salary-status"},
                ],
            },
            {"name": "Reports", "icon": "img/reports.png", "url": "/emp_attendance"},
            {"name": "Support Ticket", "icon": "img/support-ticket.png", "url": "/employee-support-ticket"},
            {"name": "Leave policy", "icon": "img/leaves.png", "url": "/leave_policy"},
            {"name": "Bug sheeet","icon": "img/all-leads.png","url":"/employee-liveshare-sheets/"},
            {'name':'chat','icon':'img/reports.png','url':'/employee_chat'},
            {'name': 'Feedback', "icon": "img/leads.png", "url": "/submit"},
 
        ],
 
        'tele_caller': [
            {"name": "Dashboard", "url": "/telecaller-dashboard", "icon": "img/dashboard.png"},
            {
                "name": "Employees", 
                "icon": "img/employee.png",
               
                "submenu": [
                        
                        {"name": "Attendance", "url": "/employee_attendances"},
                        {"name": "Employees List", "url": "/employee-list"},
                        {"name": "Personal Info", "url": "/personalinfo"},
                        {"name": "Holiday Configuration", "url": "/emp-holiday"},
                    ],
             
            },
            {
                "name": "Leaves",
                "icon": "img/leaves.png",
                "submenu": [
                    {"name": "Apply Leave", "url": "/telecaller-apply-leave"},
                    {"name": "Leave Details", "url": "/telecaller-applied-leaves"},
                    {'name':"Monthly Dashboard",'url':'/telecaller_show_leave_summary'},
                    {"name": "Absence Summary", "url": "/telecaller-leave-details"},
                ],
            },
            {"name": "Task", "icon": "img/tasks.png", "url": "/telecallertasks"},
            {
                "name": "Payroll",
                "icon": "img/payroll.png",
                "submenu": [
                    {"name": "Payslip", "url": "/telecaller-payslip"},
                    {"name": "Employee Salary Details", "url": "/telecaller-salary-status"},
                ],
            },
            {"name": "Reports", "icon": "img/reports.png", "url": "/emp_attendance"},

            {
                "name": "Leads Analytics",
                "icon": "img/all-leads.png",
                "submenu": [
                    {"name": "Lead Intake", "url": "/tele-caller-leads"},
                    {"name": "Lead Activity", "url": "/leads-report"},
                    {"name": "Candidates Report", "url": "/exam-results"},
                ],
            },
            {"name": "Invoice List", "icon": "img/invoice-list.png", "url": "/invoices"},
            {"name": "Support Ticket", "icon": "img/support-ticket.png", "url": "/telecaller-support-ticket"},
            {"name": "Leave policy", "icon": "img/leaves.png", "url": "/leave_policy"},
            {"name":"Client Details Form","icon":"img/all-leads.png","url":"/client"},
            {"name": "Bug sheeet","icon": "img/reports.png","url":"/telecaller-liveshare-sheets/"},
            {'name':'chat','icon':'img/all-leads.png','url':'/telecaller_chat'},
            {'name': 'Feedback', "icon": "img/leads.png", "url": "/submit"},

        ],
        'trainee': [
            {"name": "Dashboard","icon": "img/dashboard.png", "url": "/trainee_dashboard"},
            {"name": "Materials", "icon": "img/book.png", "url": "/materials" },
            {"name": "Tasks",  "icon": "img/tasks.png", "url": "/traineetasks"},
            {
                "name": "Leaves",
                "icon": "img/leaves.png",
                "submenu": [
                    {"name": "Apply Trainee Leave", "url": "/apply-trainee-leave"},
                    {"name": "Trainee Leave Overview", "url": "/trainee-leave-overview"},
                    {'name':"Monthly Dashboard",'url':'/trainee_show_leave_summary'},
                    {"name": "Absence Summary", "url": "/trainee-leave-details"},
                ],
            },
            {
                "name": "Employees", 
                "icon": "img/employee.png",
               
                "submenu": [
                        
                        {"name": "Attendance", "url": "/employee_attendances"},
                        {"name": "Personal Info", "url": "/personalinfo"},
                        {"name": "Employees List", "url": "/employee-list"},
                        {"name": "Holiday Configuration", "url": "/emp-holiday"},
                    ],
             
            },
            {"name":"Support Ticket","icon":"img/support-ticket.png","url":"/trainee-support-ticket"},
            {"name": "Leave policy", "icon": "img/leaves.png", "url": "/leave_policy"},
            {"name": "Bug sheeet","icon": "img/reports.png","url":"/trainee-liveshare-sheets/"},
            {'name':'chat','icon':'img/all-leads.png','url':'/trainee_chat'},
            {'name': 'Feedback', "icon": "img/leads.png", "url": "/submit"},
            {"name": "Python Training","icon": "img/reports.png",'url':"/learn/python"},

            
            
        ],


    }
 
    # Safely fetch menu based on role
    menu_items = ROLE_MENU_MAPPING.get(role, [])
    current_path = request.path

    for item in menu_items:
        item['is_active'] = False
        item['submenu_active'] = False

        if item.get('url') and current_path.startswith(item['url']):
            item['is_active'] = True

        if 'submenu' in item:
            for sub in item['submenu']:
                sub['is_active'] = current_path.startswith(sub['url'])
                if sub['is_active']:
                    item['submenu_active'] = True
 
    return {'menu_items': menu_items}
