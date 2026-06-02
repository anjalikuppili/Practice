import logging
import re
import json
import calendar
import traceback
import sys
from datetime import date, datetime, timedelta, time
from decimal import Decimal

from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.hashers import make_password
from django.http import JsonResponse, HttpResponseBadRequest
from django.db import transaction
from django.db.models import Q, Min, Max
from django.utils import timezone
from django.utils.timezone import now
from django.core.paginator import Paginator
from django.core.cache import cache
from django.conf import settings

from .models import Department, Designation, Shift, Employee, Holiday
from .forms import (EmployeeInfoForm, EmployeeOfficialInfoForm, PersonalInfoForm, DatesForm, PayrollForm, LeaveForm, HolidayForm)
from .utils import is_strong_password, parse_date_safe, safe_float, safe_int, safe_str
from .cache_utils import (
    invalidate_employee_dropdowns, 
    invalidate_employee_count, 
    invalidate_all_employee_caches,
    invalidate_holiday_related_caches,
    CACHE_KEY_DROPDOWNS,
    CACHE_KEY_TOTAL_COUNT
)

from leaves.models import Leave, LeaveConfiguration
from payroll.models import PayrollEditable
from tasks.models import Task
from dashboard_base.models import UserLoginHistory
from loginapp.models import Token
from core.decorators import admin_required
from etimeoffice.context_processors import inout_punch_context

logger = logging.getLogger(__name__)


def resolve_shift(value):
    """Resolve a shift from a posted value which may be an ID (int/str), name or code.

    Returns a Shift instance or None.
    """
    if not value:
        return None

    # If it's already a Shift instance, return it
    if isinstance(value, Shift):
        return value

    # If it's numeric (id)
    try:
        shift_id = int(value)
        return Shift.objects.filter(id=shift_id).first()
    except (TypeError, ValueError):
        pass

    # Try to lookup by name or code
    shift = Shift.objects.filter(name=value).first()
    if shift:
        return shift
    return Shift.objects.filter(code=value).first()




@login_required
@admin_required
def add_employee(request):

    departments = Department.objects.values('id', 'name')
    shifts = Shift.objects.values('id', 'name', 'code')
    designations = Designation.objects.values('id', 'name')

    employees = Employee.objects.filter(role__iexact='employee').values(
        'id',
        'first_name',
        'last_name',
        'employee_code'
    )
    managers = Employee.objects.filter(role__iexact="manager").values(
        'id',
        'first_name',
        'last_name'
    )

    
    logger.error("EXPERIENCE POST VALUE = %s", request.POST.get('experience_level'))

    if request.method == 'POST':
        logger.info("ADD EMPLOYEE HIT")
        # Field validation
        first_name = request.POST.get('first_name', '').strip()
        if not first_name:
            return JsonResponse({'error': 'First name is required'}, status=400)

        last_name = request.POST.get('last_name', '').strip()
        if not last_name:
            return JsonResponse({'error': 'Last name is required'}, status=400)

        email = request.POST.get('email', '').strip()
        if not email:
            return JsonResponse({'error': 'Email is required'}, status=400)

        email_pattern = r'^[^\s@]+@[^\s@]+\.[^\s@]{2,}$'
        if not re.match(email_pattern, email):
            return JsonResponse({'error': 'Invalid email format'}, status=400)

        password = request.POST.get('password', '').strip()
        if not password:
            return JsonResponse({'error': 'Password is required'}, status=400)

        role = request.POST.get('role', '').strip()
        if not role:
            return JsonResponse({'error': 'Role is required'}, status=400)

        employee_code = request.POST.get('employee_code', '').strip()
        if not employee_code:
            return JsonResponse({'error': 'Employee code is required'}, status=400)

        # Strong password validation
        is_valid, error_msg = is_strong_password(password)
        if not is_valid:
            return JsonResponse({'error': error_msg}, status=400)

        # Uniqueness validation
        if Employee.objects.filter(email__iexact=email).exists():
            return JsonResponse({'error': 'Email already exists'}, status=400)

        if Employee.objects.filter(employee_code=employee_code).exists():
            return JsonResponse({'error': 'Employee code already exists'}, status=400)

        # Mobile number and IFSC validation
        mobile_raw = request.POST.get('mobile_number', '').strip()
        if mobile_raw:
            mobile_digits = re.sub(r'\D', '', mobile_raw)
            if mobile_digits.startswith('91') and len(mobile_digits) > 10:
                mobile_digits = mobile_digits[2:]
            
            if not re.match(r'^[6-9]\d{9}$', mobile_digits):
                return JsonResponse({'error': 'Invalid mobile number'}, status=400)

        ifsc = request.POST.get('ifsc_code', '').strip().upper()
        if ifsc:
            if not re.match(r'^[A-Z]{4}0[A-Z0-9]{6}$', ifsc):
                return JsonResponse({'error': 'Invalid IFSC code'}, status=400)

        try:
            # DEBUG LOG: POST data
            logger.debug("=== ADD EMPLOYEE POST DATA START ===")
            for key, value in request.POST.items():
                logger.debug(f"{key}: {value}")
            logger.debug("=== ADD EMPLOYEE FILES START ===")
            for key, file in request.FILES.items():
                logger.debug(f"{key}: {file.name} ({file.size} bytes)")
            logger.debug("=== ADD EMPLOYEE DEBUG LOG END ===")

            department_id = request.POST.get('department')
            if department_id and department_id.isdigit():
                department = Department.objects.filter(id=int(department_id)).first()
            else:
                department = None

            role = request.POST.get('role', '').strip()
            if not role:
                return JsonResponse({'error': 'Role is required'}, status=400)            

            employee_assigned_to=request.POST.get('employee_assigned_to')
            selected_manager_id = request.POST.get('employee_manager')
            shift_id = request.POST.get('assigned_shift')
            shift = resolve_shift(request.POST.get('assigned_shift'))
            if not shift and request.POST.get('assigned_shift') not in [None, '', 'null', 'None']:
                return JsonResponse({'error': 'Invalid shift selected'}, status=400)
            
            manager_name = None
            if selected_manager_id:
                manager = Employee.objects.filter(id=selected_manager_id).values('first_name', 'last_name').first()
                if manager:
                    manager_name = f"{manager['first_name']} {manager['last_name']}"
                else:
                    manager_name = None
            
            # --- DATE VALIDATION (ADD HERE) ---


            dob = parse_date_safe(request.POST.get('date_of_birth'))
            join_date = parse_date_safe(request.POST.get('join_date'))

            # 1. DOB must be before join date
            if dob and join_date and dob >= join_date:
                return JsonResponse({'error': 'Date of birth must be before join date'}, status=400)

            # 2. Minimum age check (18 years)
            if dob:
                today = date.today()
                age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
                if age < 18:
                    return JsonResponse({'error': 'Employee must be at least 18 years old'}, status=400)

            # 3. Join date should not be in the future
            today = date.today()
            if join_date and join_date > today:
                return JsonResponse({'error': 'Join date cannot be in the future'}, status=400)

            # 4. Termination date must be after join date
            termination_date = parse_date_safe(request.POST.get('termination_date'))
            if termination_date and join_date and termination_date <= join_date:
                return JsonResponse({'error': 'Termination date must be after join date'}, status=400)

            # STEP 1: Create employee
            # Parse numeric payroll fields safely before creating the Employee


            basic_salary = safe_float(request.POST.get('basic_salary'))
            hra = safe_float(request.POST.get('hra'))
            conveyance_allowance = safe_float(request.POST.get('conveyance_allowance'))
            medical_allowance = safe_float(request.POST.get('medical_allowance'))
            other_allowance = safe_float(request.POST.get('other_allowance'))
            #bonus = _parse_float(request.POST.get('bonus'))

            # Salary validation
            if any(val < 0 for val in [
                basic_salary,
                hra,
                conveyance_allowance,
                medical_allowance,
                other_allowance
            ]):
                return JsonResponse({'error': 'Salary values cannot be negative'}, status=400)

            # STEP 1: Handle leaves validation (outside transaction)
            try:
                leaves_data = json.loads(request.POST.get('leaves', '[]'))
            except Exception:
                return JsonResponse({'error': 'Invalid leaves data format'}, status=400)
            if not leaves_data:
                return JsonResponse({'error': 'At least one leave is required'}, status=400)

            seen_leaves = set()
            for leave_data in leaves_data:
                leave_name = leave_data.get('leave_name')
                num_leaves = leave_data.get('number_of_leaves')

                if not leave_name or num_leaves is None:
                    return JsonResponse({'error': 'Invalid leave data'}, status=400)
                
                try:
                    if int(num_leaves) < 0:
                        return JsonResponse({'error': 'Invalid leave data'}, status=400)
                except (ValueError, TypeError):
                    return JsonResponse({'error': 'Invalid leave data'}, status=400)

                if leave_name in seen_leaves:
                    return JsonResponse({'error': 'Duplicate leave type not allowed'}, status=400)
                seen_leaves.add(leave_name)

            # STEP 2: Create employee and related data in transaction
            with transaction.atomic():
                employee = Employee.objects.create(
                first_name=first_name,
                last_name=last_name,
                email=email,
                password=make_password(request.POST.get('password')),
                designation=request.POST.get('designation'),
                employee_code=employee_code,
                job_title=request.POST.get('job_title', '').strip(),
                employee_type=request.POST.get('employee_type'),
                role=role,
                department=department,
                location=request.POST.get('location'),
                experience_level=request.POST.get('experience_level'),

                assigned_shift=shift,
                notification_to_own=request.POST.get('notification_to_own') == 'true',
                notification_to_manager=request.POST.get('notification_to_manager') == 'true',
                notification_to_admin=request.POST.get('notification_to_admin') == 'true',
                address1=request.POST.get('address1', '').strip(),
                address2=request.POST.get('address2', '').strip(),
                country=request.POST.get('country'),
                state=request.POST.get('state', '').strip(),
                city=request.POST.get('city', '').strip(),
                zip_code=request.POST.get('zip_code'),
                mobile_number=request.POST.get('mobile_number'),
                emergency_contact=request.POST.get('emergency_contact'),
                gender=request.POST.get('gender'),
                join_date=request.POST.get('join_date') or None,
                termination_date=request.POST.get('termination_date') or None,
                date_of_birth=request.POST.get('date_of_birth') or None,
                employee_language=request.POST.get('employee_language'),
                basic_salary=basic_salary,
                hra=hra,
                conveyance_allowance=conveyance_allowance,
                medical_allowance=medical_allowance,
                other_allowance=other_allowance,
                #bonus=bonus,
                uan_number=request.POST.get('uan_number'),
                bank_name=request.POST.get('bank_name', '').strip(),
                account_number=request.POST.get('account_number'),
                ifsc_code=request.POST.get('ifsc_code'),
                esi_number=request.POST.get('esi_number'),
                employee_assigned_to=manager_name,
            )
           
                invalidate_all_employee_caches()

                logger.info(f"Employee created with ID: {employee.id} and assigned to {manager_name}")
                
                # STEP 2: Handle files
                # Profile image
                image = request.FILES.get('image')
                if image:
                    employee.image = image
                    employee.save(update_fields=['image'])
                    logger.info("Profile image uploaded")
                
                # Electronic signature (independent)
                signature = (
                    request.FILES.get('electronic_signature') or
                    request.FILES.get('signature')
                )
                
                if signature:
                    employee.electronic_signature = signature
                    employee.save(update_fields=['electronic_signature'])
                    logger.info("Signature uploaded")

                # STEP 3: Handle leaves
                leave_objects = []
                for leave_data in leaves_data:
                    leave_objects.append(
                        Leave(
                                employee=employee,
                                department=str(employee.department) if employee.department else "General",
                                leave_type=leave_data.get('leave_name') or "General",
                                leave_name=leave_data.get('leave_name'),
                                short_code=leave_data.get('short_code'),
                                number_of_leaves=int(leave_data.get('number_of_leaves', 0)),
                                yearly_quota=leave_data.get('yearly_quota') or None,
                                monthly_limit=leave_data.get('monthly_limit') or None,
                                carry_forward=leave_data.get('carry_forward') or None,
                                procedure=leave_data.get('procedure') or ''
                            )
                    )
                Leave.objects.bulk_create(leave_objects)
                logger.info("Leaves created successfully")

            return JsonResponse({'success': True, 'message': 'Employee added successfully'})

        except Exception as e:
            error_trace = traceback.format_exc()
            logger.error("ADD EMPLOYEE CRASH:\n%s", error_trace)

            return JsonResponse({
                'error': str(e)
            }, status=500)

    context = {
        'emp_info_form': EmployeeInfoForm(),
        'emp_official_form': EmployeeOfficialInfoForm(),
        'personal_info_form': PersonalInfoForm(),
        'dates_form': DatesForm(),
        'departments': departments,
        'payroll_form': PayrollForm(),
        'leave_form': LeaveForm(),
        'shifts': shifts,
        'designations': designations,
        'managers': managers,
        'experience_choices': Employee.EXPERIENCE_CHOICES,
        'employees': employees,
    }
    return render(request, 'addemployee.html', context)


@login_required
@admin_required

def department(request):


    if request.method == 'POST':
        data = json.loads(request.body)
        action = data.get('action')
        
        if action == 'add':
            department_name = data.get('name')
            department_id = data.get('id')
            
            if Department.objects.filter(department_id=department_id).exists():
                return JsonResponse({'error': 'Department ID already exists'}, status=400)
                
            department = Department.objects.create(
                department_id=department_id,
                name=department_name
            )
            invalidate_employee_dropdowns()
            return JsonResponse({
                'success': True,
                'department': {
                    'id': department.department_id,
                    'name': department.name
                }
            })
            
        elif action == 'edit':
            department_id = data.get('id')
            new_name = data.get('name')
            
            try:
                department = Department.objects.get(department_id=department_id)
                department.name = new_name
                department.save()
                invalidate_employee_dropdowns()
                return JsonResponse({'success': True})
            except Department.DoesNotExist:
                return JsonResponse({'error': 'Department not found'}, status=404)
                
        elif action == 'delete':
            department_id = data.get('id')
            
            try:
                department = Department.objects.get(department_id=department_id)
                department.delete()
                invalidate_employee_dropdowns()
                return JsonResponse({'success': True})
            except Department.DoesNotExist:
                return JsonResponse({'error': 'Department not found'}, status=404)
    
    elif request.method == 'GET':
        departments = Department.objects.all()
        department_list = [{'id': dept.department_id, 'name': dept.name} 
                         for dept in departments]
        
        context = {
            
            'departments': department_list
        }
        return render(request, "department.html", context)
@login_required
@admin_required    
def department_list(request):
    departments = Department.objects.all().order_by('id')
    return render(request, 'department.html', {'departments': departments})

@login_required
@admin_required
def add_department(request):
    if request.method == 'POST':
        name = request.POST.get('name')
        if name:
            # Auto-generate department_id
            last_id = Department.objects.count() + 1
            department_id = f"DPT{last_id:03d}"
            Department.objects.create(name=name, department_id=department_id)
            invalidate_employee_dropdowns()
            messages.success(request, "Department added successfully!")
        return redirect('department_list')
    
@login_required
@admin_required    
def edit_department(request, pk):
    dept = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        name = request.POST.get('name')
        if name:
            dept.name = name
            dept.save()
            invalidate_employee_dropdowns()
            messages.success(request, "Department updated successfully!")
        return redirect('department_list')
    
@login_required
@admin_required    
def delete_department(request, pk):
    dept = get_object_or_404(Department, pk=pk)
    dept.delete()
    cache.delete("employee_dropdowns_v1")
    messages.success(request, "Department deleted successfully!")
    return redirect('department_list')

@login_required
@admin_required
def shifts(request):
    return render(request, "employee_shifts.html")

@login_required
@admin_required
@require_http_methods(["GET", "POST", "PUT", "DELETE"])
def shifts_operations(request):
    """Handles all CRUD operations for Shift"""
    if request.method == "GET":
        shifts = Shift.objects.all().order_by("id")
        data = {
            "shifts": [
                {
                    "id": s.id,
                    "code": s.code,
                    "name": s.name,
                    "in_time": s.in_time.strftime("%H:%M"),
                    "out_time": s.out_time.strftime("%H:%M"),
                    "hours": s.hours,
                    "grace_period_minutes": s.grace_period_minutes,
                }
                for s in shifts
            ]
        }
        return JsonResponse(data)

    elif request.method == "POST":
        try:
            payload = json.loads(request.body)
            shift = Shift.objects.create(
                code=payload.get("code"),
                name=payload.get("name"),
                in_time=payload.get("in_time"),
                out_time=payload.get("out_time"),
                hours=payload.get("hours"),
                grace_period_minutes=payload.get("grace_period_minutes", 120),
            )
            invalidate_employee_dropdowns()
            return JsonResponse({"message": "Shift added", "id": shift.id})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)

    elif request.method == "PUT":
        try:
            payload = json.loads(request.body)
            shift = Shift.objects.get(id=payload.get("id"))

            shift.code = payload.get("code", shift.code)
            shift.name = payload.get("name", shift.name)
            shift.in_time = payload.get("in_time", shift.in_time)
            shift.out_time = payload.get("out_time", shift.out_time)
            shift.hours = payload.get("hours", shift.hours)
            shift.grace_period_minutes = payload.get("grace_period_minutes", shift.grace_period_minutes)
            shift.save()
            invalidate_employee_dropdowns()

            return JsonResponse({"message": "Shift updated"})
        except Shift.DoesNotExist:
            return JsonResponse({"error": "Shift not found"}, status=404)
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)

    elif request.method == "DELETE":
        try:
            payload = json.loads(request.body)
            shift_id = payload.get("id")
            shift = Shift.objects.get(id=shift_id)
            shift.delete()
            invalidate_employee_dropdowns()
            return JsonResponse({"message": "Shift deleted"})
        except Shift.DoesNotExist:
            return JsonResponse({"error": "Shift not found"}, status=404)
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)

    return JsonResponse({"error": "Invalid request"}, status=400)


@admin_required
@login_required
def add_designation(request):


    
    name = request.POST.get('name')
    if not name:
        return JsonResponse({'error': 'Designation name is required'}, status=400)
    #prevent duplicates
    if Designation.objects.filter(name__iexact=name).exists():
        return JsonResponse({'error': 'Designation already exists'}, status=400)

    designation = Designation.objects.create(name=name)
    invalidate_employee_dropdowns()

    return JsonResponse({'id': designation.id, 'name': designation.name})


@admin_required
@login_required
def edit_designation(request, id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid request method'}, status=405)

    designation = get_object_or_404(Designation, id=id)
    name = request.POST.get('name')

    if not name:
        return JsonResponse({'error': 'Designation name required'}, status=400)

    designation.name = name
    designation.save()
    invalidate_employee_dropdowns()
    return JsonResponse({'id': designation.id, 'name': designation.name})


@admin_required
@login_required
def delete_designation(request, id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid request method'}, status=405)

    designation = get_object_or_404(Designation, id=id)
    designation.delete()
    invalidate_employee_dropdowns()
    return JsonResponse({'success': True})


@admin_required
@login_required
def get_designations(request):


    designations = list(Designation.objects.values('id', 'name'))
    return render(request, 'designation.html', {'designations': designations})


 
@login_required
def employee_overall_list(request):
    """Retrieve and display a list of employees."""
   
    auth_token = request.session.get('auth_token', None)
    role = getattr(request.user, 'role', None)
 
    if auth_token:
        try:
            token = Token.objects.get(token=auth_token)
            if token.is_expired():
                request.session.pop("auth_token", None)
                auth_token = None
        except Token.DoesNotExist:
            request.session.pop("auth_token", None)
            auth_token = None

 
# If specific employee ID is passed, show details
    employee_id = request.GET.get('id')
    if employee_id:
        if request.user.role != 'admin':
            return redirect('employee_overall_list')
        try:
            employee = Employee.objects.get(pk=employee_id)
            employees = [employee]
        except Employee.DoesNotExist:
            employee = None
            employees = []
        return render(request, 'employeelist.html', {
            'token': auth_token,
            'employees': employees,
            'employee': employee,
            'show_details': True
        })

 
    # Handle search
    search_query = request.GET.get('search', '').strip()

    employees = Employee.objects

    # 🔹 Apply filters FIRST
    search_query = request.GET.get('search', '').strip()

    if search_query:
        if search_query.isdigit():
            # 🔹 FAST PATH (indexed fields)
            employees = employees.filter(
                Q(employee_code__istartswith=search_query) |
                Q(mobile_number__istartswith=search_query)
            )
        else:
            # 🔹 TEXT SEARCH (optimized)
            employees = employees.filter(
                Q(first_name__istartswith=search_query) |
                Q(last_name__istartswith=search_query) |
                Q(job_title__icontains=search_query) |
                Q(department__icontains=search_query) |
                Q(designation_name__icontains=search_query)
            )

    if role in ['employee', 'tele_caller']:
        employees = employees.filter(role__in=['employee', 'tele_caller'])

    employees = employees.values(
        'id',
        'employee_code',
        'first_name',
        'last_name',
        'department',
        'role',
        'job_title',
        'designation_name',
        'email',

    )

    employees = employees.order_by('employee_code')
   
    paginator = Paginator(employees, 10)

    # 🔹 Optimize pagination COUNT query with caching
    # Only use cached count if NO filters are applied
    is_filtered = search_query or request.GET.get('department') or request.GET.get('role') or (role in ['employee', 'tele_caller'])
    
    if not is_filtered:
        count_key = CACHE_KEY_TOTAL_COUNT
        total_count = cache.get(count_key)
        if total_count is None:
            total_count = Employee.objects.count()
            cache.set(count_key, total_count, timeout=300)
        paginator._count = total_count

    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
 
    # Render employee list
    return render(request, 'employeelist.html', {
        'token': auth_token,
        'employees': page_obj,  # pass paginated employees
        'search_query': search_query,
        'show_details': False,
        'page_obj': page_obj,   # so template can use pagination controls
    })
 



from django.http import JsonResponse

@login_required
def employee_search_api(request):
    query = request.GET.get('q', '').strip()

    if not query:
        return JsonResponse({'results': []})

    if request.user.role == 'admin':
        qs = Employee.objects.all()
    else:
        qs = Employee.objects.filter(role__in=['employee', 'tele_caller'])

    employees = qs.filter(
        Q(first_name__icontains=query) |
        Q(last_name__icontains=query) |
        Q(employee_code__icontains=query)
    ).values('id', 'first_name', 'last_name', 'employee_code')[:10]

    results = [
        {
            'id': emp['id'],
            'name': f"{emp['first_name']} {emp['last_name']}",
            'code': emp['employee_code']
        }
        for emp in employees
    ]

    return JsonResponse({'results': results}) 

 
  

@login_required
@admin_required
def employee_details_page(request, employee_id):
    """Render employee details popup with dynamic dropdown data."""

    
    try:
        employee = Employee.objects.get(id=employee_id)
    except Employee.DoesNotExist:
        messages.error(request, "Employee not found")
        return redirect('employee_overall_list')


    departments = Department.objects.values('id', 'name')
    designations = Designation.objects.values('id', 'name')
    managers = Employee.objects.filter(role__iexact="manager").values('id', 'first_name', 'last_name')
    shifts = Shift.objects.values('id', 'name', 'code')

    context = {
        'employee': employee,
        'departments': departments,
        'designations': designations,
        'managers': managers,
        'shifts': shifts,
        'show_details': True,  
    }

    return render(request, 'employeelist.html', context)


@login_required
@admin_required
def employee_details(request, employee_id):
 
 
    try:
         employee = Employee.objects.select_related('assigned_shift').only(
             "first_name",
             "last_name",
             "email",
             "mobile_number",
             "employee_language",
             "image",
             "electronic_signature",
             "employee_code",
             "department",
             "job_title",
             "role",
             "designation",
             "designation_name",
             "employee_assigned_to",
             "assigned_shift",
             "assigned_shift__name",
             "date_of_birth",
             "join_date",
             "termination_date",
             "basic_salary",
             "hra",
             "conveyance_allowance",
             "medical_allowance",
             "other_allowance",
             "bank_name",
             "account_number",
             "ifsc_code",
             "uan_number",
             "esi_number"
         ).get(id=employee_id)
    except Employee.DoesNotExist:
         return JsonResponse({'status': 'error', 'message': 'Employee not found'}, status=404)


    leaves = Leave.objects.filter(employee=employee).values(
        'leave_name',
        'short_code',
        'number_of_leaves'
    )
    designations = Designation.objects.values('id', 'name')

    total_earnings = (
        Decimal(employee.basic_salary or 0)
        + Decimal(employee.hra or 0)
        + Decimal(employee.conveyance_allowance or 0)
        + Decimal(employee.medical_allowance or 0)
        + Decimal(employee.other_allowance or 0)
        
    )

    data = {
        'status': 'success',
        'role': employee.role,

        'designations': [{'id': desig['id'], 'name': desig['name']} for desig in designations],

        'personal_info': {
            'first_name': employee.first_name or '',
            'last_name': employee.last_name or '',
            'email': employee.email or '',
            'phone': employee.mobile_number or '',
            'profile_picture': employee.image.url if employee.image else '',
            'signature': employee.electronic_signature.url if employee.electronic_signature else None,
            'languages': employee.employee_language or '',
        },

        "official_info": {
            "employee_code": employee.employee_code or '',
            "designation": str(employee.designation or ''),
            "designation_name": str(employee.designation_name or ''),
            "department": str(employee.department or ''),
            "department_name": str(employee.department or ''),
            "job_title": employee.job_title or '',
            "role": employee.role or '',
            "assigned_manager": employee.employee_assigned_to or '',
            "assigned_manager_name": employee.employee_assigned_to or '',
            "assigned_shift": str(employee.assigned_shift.name) if employee.assigned_shift else '',
        },


        'dates': {
            'join_date': employee.join_date.strftime('%Y-%m-%d') if employee.join_date else '',
            'termination_date': employee.termination_date.strftime('%Y-%m-%d') if employee.termination_date else '',
            'date_of_birth': employee.date_of_birth.strftime('%Y-%m-%d') if employee.date_of_birth else '',
        },

        #  Payroll section with computed total earnings
        'payroll': {
            'basic_salary': float(employee.basic_salary or 0),
            'hra': float(employee.hra or 0),
            'conveyance_allowance': float(employee.conveyance_allowance or 0),
            'medical_allowance': float(employee.medical_allowance or 0),
            'other_allowance': float(employee.other_allowance or 0),
            #'bonus': float(employee.bonus or 0),
            'bank_name': (employee.bank_name or '').strip(),
            'account_number': (employee.account_number or '').strip(),
            'ifsc_code': (employee.ifsc_code or '').strip(),
            'uan_number': (employee.uan_number or '').strip(),
            'esi_number': (employee.esi_number or '').strip(),
            'total_earnings': float(total_earnings),  
        },


        'leaves': [
            {
                'leave_name': leave['leave_name'],
                'short_code': leave['short_code'],
                'count': leave['number_of_leaves'],
            }
            for leave in leaves
        ],
    }

    return JsonResponse(data)

@login_required
@admin_required
def update_employee(request, employee_id):
    """Update employee details and return updated section data."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)
 
    #  Get employee
    try:
        employee = Employee.objects.get(id=employee_id)
    except Employee.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Employee not found'}, status=404)
 
    try:
        section = (request.POST.get('section') or '').strip()
 
        invalidate_employee_dropdowns()

        with transaction.atomic():
 
            # ---------------- PERSONAL ----------------
            if section == 'personal':
                employee.first_name = request.POST.get('first_name', '').strip()
                employee.last_name = request.POST.get('last_name', '').strip()
                email = request.POST.get('email', '').strip()
                if not email:
                    return JsonResponse({'status': 'error', 'message': 'Email cannot be empty'}, status=400)
                employee.email = email
                employee.mobile_number = request.POST.get('phone', '').strip()
                employee.employee_language = request.POST.get('languages', '').strip()
 
                # File uploads
                if 'profile_picture' in request.FILES:
                    employee.image = request.FILES['profile_picture']

                signature = (
                    request.FILES.get('electronic_signature') or
                    request.FILES.get('signature')
                )
                
                if signature:
                    employee.electronic_signature = signature
 
                employee.save()
 
                updated = {
                    'first_name': employee.first_name,
                    'last_name': employee.last_name,
                    'email': employee.email,
                    'phone': employee.mobile_number,
                    'profile_picture': employee.image.url if employee.image else '',
                    'signature': employee.electronic_signature.url if employee.electronic_signature else '',
                    'languages': employee.employee_language,
                }
                return JsonResponse({'status': 'success', 'message': 'Personal info updated', 'personal_info': updated})
 
            # ---------------- PROFILE PICTURE ----------------
            elif section in ['profile', 'profile_picture']:
 
                new_file = request.FILES.get('profile_picture') or request.FILES.get('image')
                if not new_file:
                    return JsonResponse({'status': 'error', 'message': 'No image uploaded.'}, status=400)
 
                # ------------------------
                # FORCE FIXED FILENAME
                # ------------------------
                ext = new_file.name.split('.')[-1].lower()
 
                first = (employee.first_name or "").lower().replace(" ", "_")
                last = (employee.last_name or "").lower().replace(" ", "_")
 
                if not first:
                    first = "employee"
                if not last:
                    last = "user"
 
                fixed_name = f"{first}_{last}.{ext}"
                new_file.name = fixed_name
 
                # SAVE (this will overwrite if same name)
                employee.image = new_file
                employee.save()
 
                return JsonResponse({
                    'status': 'success',
                    'message': 'Profile picture updated',
                    'personal_info': {
                        'profile_picture': employee.image.url if employee.image else ''
                    }
                })
 
            # ---------------- OFFICIAL ----------------
            elif section == 'official':

 
                # Employee code
                code = safe_str(request.POST.get('employee_code'))
                if code and Employee.objects.exclude(id=employee.id).filter(employee_code=code).exists():
                    return JsonResponse({'status': 'error', 'message': 'Employee code already exists'}, status=400)
                employee.employee_code = code
 
                # Designation
                designation_val = safe_str(request.POST.get('designation'))
                if designation_val:
                    if designation_val.isdigit():
                        desig = Designation.objects.filter(id=int(designation_val)).first()
                        if desig:
                            employee.designation = str(desig.id)
                            employee.designation_name = desig.name
                    else:
                        desig = Designation.objects.filter(name__iexact=designation_val).first()
                        if desig:
                            employee.designation = str(desig.id)
                            employee.designation_name = desig.name
                        else:
                            employee.designation = designation_val
                            employee.designation_name = designation_val
                else:
                    employee.designation = None
                    employee.designation_name = None
 
                # Department
                dept_val = safe_str(request.POST.get('department'))
                if dept_val:
                    if dept_val.isdigit():
                        dept = Department.objects.filter(id=int(dept_val)).first()
                        employee.department = dept.name if dept else dept_val
                    else:
                        employee.department = dept_val
                else:
                    employee.department = None
 
               
                # Assigned Manager (FIX: sync FK + legacy)
                manager_val = safe_str(request.POST.get('assigned_manager'))

                if manager_val:
                    if manager_val.isdigit():
                        m = Employee.objects.filter(id=int(manager_val)).first()

                        if m:
                            # NEW (IMPORTANT FIX)
                            employee.assigned_to = m

                            #  LEGACY (keep as is)
                            employee.employee_assigned_to = f"{m.first_name} {m.last_name}"
                        else:
                            employee.employee_assigned_to = manager_val
                            employee.assigned_to = None
                    else:
                        employee.employee_assigned_to = manager_val
                        employee.assigned_to = None
                else:
                    employee.employee_assigned_to = None
                    employee.assigned_to = None
 
                # Assigned Shift
                shift_val = safe_str(request.POST.get('assigned_shift'))
                if shift_val:
                    if shift_val.isdigit():
                        shift = Shift.objects.filter(id=int(shift_val)).first()
                        employee.assigned_shift = shift
                    else:
                        employee.assigned_shift = Shift.objects.filter(name=shift_val).first()
                else:
                    employee.assigned_shift = None
 
                employee.job_title = safe_str(request.POST.get('job_title'))
                role_val = safe_str(request.POST.get('role'))
                ALLOWED_ROLES = ["admin", "manager", "tele_caller", "employee", "trainee"]
 
                if role_val:
                    if role_val not in ALLOWED_ROLES:
                        return JsonResponse({'status': 'error', 'message': 'Invalid role'}, status=400)
                    employee.role = role_val
                employee.save()
 
                updated = {
                    'employee_code': employee.employee_code or '',
                    'job_title': employee.job_title or '',
                    'designation': employee.designation_name or '',
                    'department': employee.department or '',
                    'role': employee.role or '',
                    'assigned_manager': employee.employee_assigned_to or '',
                    'assigned_shift': employee.assigned_shift.name if employee.assigned_shift else '',
                }
                return JsonResponse({'status': 'success', 'message': 'Official info updated', 'official_info': updated})
 
            # ---------------- DATES ----------------
            elif section == 'dates':

 
                employee.join_date = parse_date_safe(request.POST.get('join_date')) or employee.join_date
                employee.termination_date = parse_date_safe(request.POST.get('termination_date')) or employee.termination_date
                employee.date_of_birth = parse_date_safe(request.POST.get('date_of_birth')) or employee.date_of_birth
                employee.save()
 
                updated = {
                    'join_date': employee.join_date.strftime('%Y-%m-%d') if employee.join_date else '',
                    'termination_date': employee.termination_date.strftime('%Y-%m-%d') if employee.termination_date else '',
                    'date_of_birth': employee.date_of_birth.strftime('%Y-%m-%d') if employee.date_of_birth else '',
                }
                return JsonResponse({'status': 'success', 'message': 'Dates updated', 'dates': updated})
 
            # ---------------- PAYROLL ----------------
            elif section == 'payroll':
                return JsonResponse({
                    'status': 'error',
                    'message': 'Payroll editing is not allowed from employee module'
                }, status=403) 
            
            # ---------------- LEAVES ----------------
            elif section == 'leaves':
                """
                Dynamic update of all leave records from editable frontend.
                """
                Leave.objects.filter(employee=employee).delete()
 
                post_keys = list(request.POST.keys())
                indexes = sorted(set([
                    k.split('_')[-1]
                    for k in post_keys
                    if '_' in k and k.split('_')[-1].isdigit()
                ]))
 

 
                updated_leaves = []
                for idx in indexes:
                    leave_name = request.POST.get(f'leave_name_{idx}', '').strip()
                    short_code = request.POST.get(f'short_code_{idx}', '').strip()
                    count = safe_int(request.POST.get(f'count_{idx}', '0'))
 
                    if not leave_name and not short_code:
                        continue
 
                    leave_obj = Leave.objects.create(
                        employee=employee,
                        leave_name=leave_name or '-',
                        short_code=short_code or '',
                        number_of_leaves=count
                    )
 
                    updated_leaves.append({
                        'leave_name': leave_obj.leave_name,
                        'short_code': leave_obj.short_code,
                        'count': leave_obj.number_of_leaves
                    })
 
                return JsonResponse({
                    'status': 'success',
                    'message': 'Leaves updated successfully',
                    'leaves': updated_leaves
                })
            
            # ---------------- SIGNATURE ONLY ----------------
            elif section == 'signature':
                signature = request.FILES.get('electronic_signature') or request.FILES.get('signature')
                if not signature:
                    return JsonResponse({'status': 'error', 'message': 'No signature uploaded'}, status=400)
            
                employee.electronic_signature = signature
                employee.save()
            
                return JsonResponse({
                    'status': 'success',
                    'message': 'Signature updated successfully',
                    'personal_info': {
                        'signature': employee.electronic_signature.url
                    }
                })
 
            # ---------------- PAYROLL ACCOUNT ----------------
            elif section == 'payroll-account':
                employee.bank_name = request.POST.get('bank_name', '').strip()
                employee.account_number = request.POST.get('account_number', '').strip()
                employee.ifsc_code = request.POST.get('ifsc_code', '').strip()
                employee.esi_number = request.POST.get('esi_number', '').strip()
                employee.save()

                return JsonResponse({
                    'status': 'success',
                    'message': 'Payroll account details updated',
                    'payroll': {
                        'bank_name': employee.bank_name,
                        'account_number': employee.account_number,
                        'ifsc_code': employee.ifsc_code,
                        'esi_number': employee.esi_number,
                    }
                })

            # ---------------- UNKNOWN SECTION ----------------
            return JsonResponse({'status': 'error', 'message': 'Unknown section'}, status=400)
 
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
 

@login_required
@admin_required
def delete_employee(request, employee_id):
    logger.info(f"Delete request received for employee {employee_id}")
    
    if request.method != 'POST':
        logger.warning(f"Invalid method {request.method} for employee deletion")
        return JsonResponse({
            'status': 'error', 
            'message': 'Invalid request method'
        }, status=405)

    try:
        with transaction.atomic():
            # Get the employee or return 404
            employee = get_object_or_404(Employee, id=employee_id)
            
            # Store name for logging
            employee_name = f"{employee.first_name} {employee.last_name}"
            logger.info(f"Found employee to delete: {employee_name} (ID: {employee_id})")
            
            try:
                # Delete related records first
                tasks_deleted = Task.objects.filter(employee=employee).delete()
                leaves_deleted = Leave.objects.filter(employee=employee).delete()
                payroll_deleted = PayrollEditable.objects.filter(employee=employee).delete()
                history_deleted = UserLoginHistory.objects.filter(user=employee).delete()
                
                logger.info(f"Deleted related records for {employee_name}:")
                logger.info(f"- Tasks: {tasks_deleted[0]}")
                logger.info(f"- Leaves: {leaves_deleted[0]}")
                logger.info(f"- Payroll: {payroll_deleted[0]}")
                logger.info(f"- Login History: {history_deleted[0]}")
                
                # Delete the employee
                employee.delete()
                
                invalidate_all_employee_caches()

                logger.info(f"Successfully deleted employee {employee_name}")
                
                return JsonResponse({
                    'status': 'success',
                    'message': f'Employee {employee_name} deleted successfully'
                })
                
            except Exception as e:
                logger.error(f"Error during deletion of related records: {str(e)}")
                raise
            
    except Employee.DoesNotExist:
        logger.error(f"Employee {employee_id} not found")
        return JsonResponse({
            'status': 'error',
            'message': 'Employee not found'
        }, status=404)
        
    except Exception as e:
        logger.error(f"Error deleting employee {employee_id}: {str(e)}")
        logger.error(traceback.format_exc())
        return JsonResponse({
            'status': 'error',
            'message': f'An error occurred while deleting the employee: {str(e)}'
        }, status=500)

def daterange(start_date, end_date):
    for n in range((end_date - start_date).days + 1):
        yield start_date + timedelta(n)


@login_required
def get_holidays(request):
    # Get WEEK_OFF_DAYS from settings - it's a list of day indices (0=Sunday, 6=Saturday)
    python_days = getattr(settings, "WEEK_OFF_DAYS", [6])

    # Convert Python weekday to JS weekday
    week_off_days = [(d + 1) % 7 for d in python_days]
    # Convert list to count for template display
    week_off_count = len(week_off_days)
 
 
    # ✅ ROLE CHECK (SINGLE SOURCE OF TRUTH)
    user = request.user
    can_manage_holidays = (
        user.is_superuser or
        user.is_staff or
        getattr(user, 'role', None) in ['admin', 'manager']
    )
 
    # ADD HOLIDAY (ADMIN / MANAGER ONLY)
    if request.method == "POST":
 
        if not can_manage_holidays:
            return JsonResponse({'error': 'Permission denied'}, status=403)
 
        data = json.loads(request.body)
 
        start = parse_date_safe(data.get('start_date'))
        end = parse_date_safe(data.get('end_date'))
        
        if not start or not end:
            return JsonResponse({'error': 'Invalid date format'}, status=400)
 
        # ✅ OVERLAPPING DATE CHECK
        overlap_exists = Holiday.objects.filter(
            Q(start_date__lte=end) &
            Q(end_date__gte=start)
        ).exists()
 
        if overlap_exists:
            return JsonResponse({
                'error': 'Holiday already exists in the selected date range'
            }, status=400)
 
        Holiday.objects.create(
            start_date=start,
            end_date=end,
            holiday_name=data['holiday_name'],
            num_days=data['num_days']
        )
 
        invalidate_holiday_related_caches()
        return JsonResponse({'message': 'Holiday added successfully'})
 
 
    # ✅ FETCH HOLIDAYS FOR ALL USERS
    holidays = list(Holiday.objects.order_by('start_date').values(
        'id', 'start_date', 'end_date', 'holiday_name', 'num_days'
    ))
    
    for h in holidays:
        h['start_date'] = h['start_date'].strftime('%Y-%m-%d')
        h['end_date'] = h['end_date'].strftime('%Y-%m-%d')

 
    now_year = timezone.now().year
 
    return render(request, "holidays.html", {
        'holidays': json.dumps(holidays),
        'current_year': now_year,
        'year_range': range(now_year - 5, now_year + 6),
        'can_manage_holidays': can_manage_holidays,
        'week_off': week_off_count,
        'week_off_days': json.dumps(week_off_days),
    })
 
 
@login_required
@admin_required
def set_weekoff(request):
    if request.method == "POST":
        data = json.loads(request.body)
        request.session["week_off_days"] = int(data.get("week_off", 2))
        return JsonResponse({"status": "ok"})

@login_required
@admin_required
def update_holiday(request):
    if request.method == "POST":
        data = json.loads(request.body)
        try:
            holiday = Holiday.objects.get(id=data['id'])
            holiday.start_date = parse_date_safe(data.get('start_date'))
            holiday.end_date   = parse_date_safe(data.get('end_date'))
            
            if not holiday.start_date or not holiday.end_date:
                return JsonResponse({'error': 'Invalid date format'}, status=400)

 

            holiday.holiday_name = data['holiday_name']
            holiday.num_days   = int(data['num_days'])
            holiday.save()
            invalidate_holiday_related_caches()
            return JsonResponse({"message": "Holiday updated successfully"})
        except Holiday.DoesNotExist:
            return JsonResponse({"error": "Holiday not found"})


@login_required
@admin_required
def delete_holiday(request):
    data = json.loads(request.body)
    Holiday.objects.filter(id=data["id"]).delete()
    invalidate_holiday_related_caches()
    return JsonResponse({"status": "deleted"})

def dashboard_view(request):
    context = {}
    # if request.user.is_authenticated:
    context['user_role'] = request.user.role
    return render(request, 'addemployee.html', context)


@login_required
@admin_required
def leaveconfiguration_view(request):
    edit_leave = None

    if request.method == "POST":
        leave_id = request.POST.get("leave_id")
        leave_name = request.POST.get("leave_name")
        short_code = request.POST.get("short_code")
        number_of_leaves = request.POST.get("number_of_leaves")
        yearly_quota = request.POST.get("yearly_quota")
        monthly_limit = request.POST.get("monthly_limit")
        carry_forward = request.POST.get("carry_forward")
        procedure = request.POST.get("procedure")

        if leave_id:  # Update existing leave
            leave = get_object_or_404(Leave, id=leave_id)
            leave.leave_name = leave_name
            leave.short_code = short_code
            leave.number_of_leaves = number_of_leaves
            leave.yearly_quota = yearly_quota
            leave.monthly_limit = monthly_limit
            leave.carry_forward = carry_forward
            leave.procedure = procedure
            leave.save()
        else:  # Add new leave
            Leave.objects.create(
                leave_name=leave_name,
                short_code=short_code,
                number_of_leaves=number_of_leaves,
                yearly_quota=yearly_quota,
                monthly_limit=monthly_limit,
                carry_forward=carry_forward,
                procedure=procedure
            )
        return redirect('leaveconfiguration')

    # GET request
    leave_configurations = Leave.objects.all()
    return render(request, 'leave_configuration.html', {
        'leave_configurations': leave_configurations,
        'edit_leave': edit_leave
    })


@login_required
@admin_required
def leaveconfiguration_edit(request, id):
    leave = get_object_or_404(Leave, id=id)
    leave_configurations = Leave.objects.all()
    return render(request, 'leave_configuration.html', {
        'edit_leave': leave,
        'leave_configurations': leave_configurations
    })

@login_required
@admin_required
def delete_leave(request, id):
    leave = get_object_or_404(Leave, id=id)
    leave.delete()
    return redirect('leaveconfiguration')

@login_required
def employee_dropdowns(request):
    cache_key = CACHE_KEY_DROPDOWNS
    cached = cache.get(cache_key)

    if cached:
        return JsonResponse(cached)

    try:
        departments = list(Department.objects.values('id', 'name'))
        designations = list(Designation.objects.values('id', 'name'))
        shifts = list(Shift.objects.values('id', 'code'))

        employees_qs = Employee.objects.only(
            'id',
            'first_name',
            'last_name',
            'email'
        )[:200]
        
        managers = []

        for emp in employees_qs:
            first = emp.first_name or ''
            last = emp.last_name or ''
            full_name = f"{first} {last}".strip()
            
            if not full_name:
                full_name = getattr(emp, 'username', None) or getattr(emp, 'email', None) or "Unnamed"

            managers.append({
                "id": emp.id,
                "name": full_name
            })

        response_data = {
            "status": "success",
            "departments": departments,
            "designations": designations,
            "shifts": shifts,
            "managers": managers,
        }
        
        cache.set(cache_key, response_data, timeout=300)
        return JsonResponse(response_data)

    except Exception as e:
        print("Error in employee_dropdowns:", e)
        return JsonResponse({"status": "error", "message": str(e)}, status=500)
    

 



@login_required
def employee_attendances(request):
    user = request.user

    selected_month = int(request.GET.get('month', date.today().month))
    selected_year = int(request.GET.get('year', date.today().year))

    from_date = date(selected_year, selected_month, 1)
    last_day = calendar.monthrange(selected_year, selected_month)[1]
    to_date = date(selected_year, selected_month, last_day)

    week_off_days = getattr(settings, "WEEK_OFF_DAYS", [6])

    api_context = inout_punch_context(
        request,
        emp_code=user.employee_code,
        from_date=from_date,
        to_date=to_date
    )

    api_data = api_context.get("InOutPunchData", [])

    api_map = {}
    for rec in api_data:
        try:
            d = datetime.strptime(rec["DateString"], "%d/%m/%Y").date()
            api_map[d] = rec
        except:
            continue

    # HOLIDAY SET
    holiday_set = set()
    for h in Holiday.objects.filter(
        start_date__lte=to_date,
        end_date__gte=from_date
    ).only('start_date', 'end_date'):
        d = h.start_date
        while d <= h.end_date:
            holiday_set.add(d)
            d += timedelta(days=1)

    events = []

    for day in range(1, last_day + 1):
        dt = date(selected_year, selected_month, day)

        rec = api_map.get(dt)
        intime = (rec.get("INTime") if rec else "") or ""
        intime = intime.strip()

        is_holiday = dt in holiday_set
        is_weekoff = dt.weekday() in week_off_days
        is_present = intime and intime != "--:--"

        if is_holiday and is_present:
            event_type = "holiday-present"
        elif is_holiday:
            event_type = "holiday"
        elif is_weekoff:
            event_type = "off"
        elif is_present:
            event_type = "present"
        else:
            event_type = "absent"

        events.append({
            "start": dt.isoformat(),
            "type": event_type
        })

    return render(request, 'employee_attendence.html', {
        "events": json.dumps(events),
        "selected_month": selected_month,
        "selected_year": selected_year
    })
 
 

 

 
@login_required
@admin_required
def employee_password_reset(request, emp_id):
    employee = get_object_or_404(Employee, id=emp_id)
 
    if request.method == "POST":
        password = request.POST.get("password")
        confirm_password = request.POST.get("confirm_password")
 
        if not password or not confirm_password:
            messages.error(request, "All fields are required")
            return redirect(request.path)
 
        if password != confirm_password:
            messages.error(request, "Passwords do not match")
            return redirect(request.path)
 
        is_valid, error_msg = is_strong_password(password)
        if not is_valid:
            messages.error(request, error_msg)
            return redirect(request.path)
 
        employee.password = make_password(password)
        employee.save()
 
        messages.success(
            request,
            f"Password reset successfully for {employee.first_name}"
        )
 
        return redirect('employee_overall_list')
 
    return render(
        request,
        'reset_password.html',
        {'employee': employee}
    )
 
@login_required
def update_profile_image(request):
    if request.method == "POST" and request.FILES.get("profile_image"):
        request.user.profile_image = request.FILES["profile_image"]
        request.user.save(update_fields=["profile_image"])
 
        # 👇 stay on SAME page
        return redirect(request.META.get("HTTP_REFERER", "/"))
 
    return redirect("/")




@login_required
def personalinfo(request):
    employee = request.user
    context = {
        'employee': employee
    }
    return render(request, 'personalinfo.html', context)
