from django.shortcuts import render, redirect,get_object_or_404
from loginapp.models import Token
from datetime import datetime, timedelta, time,date
from django.db.models import OuterRef, Subquery, Count,Q,Value,Min,Max
from leaves.models import Leave
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from add_employee.models import Employee,Holiday
from dashboard_base.models import UserLoginHistory
from collections import defaultdict
from tasks.models import Task,Project
import openpyxl
from django.template.loader import render_to_string
from django.core.cache import cache
from core.decorators import admin_required

from reports.forms import AttendanceFilterForm
from django.db.models.functions import Concat, Lower
from django.http import JsonResponse, HttpResponse
from openpyxl.utils import get_column_letter
import calendar, json
from django.db.models.functions import TruncDate
from calendar import monthrange
from leave_summary.models import LeaveSummary
from leave_summary.views import leave_summary_view
from leads.models import Lead
from support_ticket.models import Ticket
from etimeoffice.context_processors import inout_punch_context 
from django.conf import settings
from datetime import datetime
from collections import defaultdict
from django.utils import timezone
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from datetime import datetime, timedelta
from collections import defaultdict
from .services import *
from .selectors import *

from datetime import datetime, timedelta
from collections import defaultdict
from django.utils import timezone
from django.conf import settings








def get_lead_summary_data():
    return (
        Employee.objects
        .annotate(lead_count=Count("created_leads"))
        .filter(lead_count__gt=0)
        .only("id", "first_name")   # prevent loading full model
        .order_by("-lead_count")
    )



User = get_user_model()

@admin_required
@login_required
def dashboard(request):

    user = request.user

    
    context = get_dashboard_core_data(request)


    context.update({
        "user": user,
        "today": timezone.now().date(),
    })

    return render(request, "dashboard.html", context)

@login_required
def emp_attendance(request):
    """
    Fetch attendance data from ETimeOffice API.
    Shows ONLY the logged-in user's records.
    """
    #  Logged-in user's employee code
    emp_code = getattr(request.user, "employee_code", None)
    if not emp_code or not str(emp_code).strip():
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"error": "No employee code found for user"}, status=400)
        return render(request, "emp_reports.html", {"error": "No employee code found for user"})

    # Handle AJAX data request
    if request.method == "GET" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        from_date = request.GET.get("from_date") or request.GET.get("start_date")
        to_date = request.GET.get("to_date") or request.GET.get("end_date")
 
        api_data = inout_punch_context(request, emp_code=emp_code)
        InOutPunchData = api_data.get("InOutPunchData", [])
 
        # Filter data for this user only
        user_records = [
            rec for rec in InOutPunchData
            if str(rec.get("Empcode")).strip() == str(emp_code).strip()
        ]
 
        #  Filter by selected date range
        filtered_records = []
        try:
            from_dt = datetime.strptime(from_date, "%Y-%m-%d").date() if from_date else None
            to_dt = datetime.strptime(to_date, "%Y-%m-%d").date() if to_date else None
        except Exception:
            return JsonResponse({"error": "Invalid date format"}, status=400)
 
        for rec in user_records:
            try:
                record_date = datetime.strptime(rec.get("DateString"), "%d/%m/%Y").date()
            except Exception:
                continue
 
            if (not from_dt or record_date >= from_dt) and (not to_dt or record_date <= to_dt):
                filtered_records.append({
                    "emp_id": rec.get("Empcode", ""),
                    "emp_name": rec.get("Name", ""),
                    "date": rec.get("DateString", ""),
                    "in_time": rec.get("INTime", "-"),
                    "out_time": rec.get("OUTTime", "-"),
                    "work_hours": rec.get("WorkTime", "-"),
                    "status": rec.get("Status", ""),
                })
 
        return JsonResponse({"attendance_data": filtered_records})
 
    # Non-AJAX (page load)
    context = inout_punch_context(request, emp_code=emp_code)
    return render(request, "emp_reports.html", context)



from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import landscape, A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from io import BytesIO

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(total_pages)
            super().showPage()
        super().save()

    def draw_page_number(self, total_pages):
        width, height = landscape(A4)
        self.setFont("Helvetica", 10)
        self.drawRightString(width - 30, 20,
                             f"Page {self._pageNumber} of {total_pages}")



@login_required
def download_attendance(request):

    emp_code = getattr(request.user, "employee_code", None)
    if not emp_code or not str(emp_code).strip():
        return HttpResponse("No employee code found for user", status=400)

    from_date_str = request.GET.get("from_date")
    to_date_str = request.GET.get("to_date")


    #  Check empty first
    if not from_date_str or not to_date_str:
        return HttpResponse("Please select both From Date and To Date", status=400)

    try:
        from_date = datetime.strptime(from_date_str, "%Y-%m-%d").date()
        to_date = datetime.strptime(to_date_str, "%Y-%m-%d").date()
    except Exception:
        return HttpResponse("Invalid date format", status=400)

    api_data = inout_punch_context(request, emp_code=emp_code).get("InOutPunchData", [])
    filtered = []

    for rec in api_data:
        try:
            rec_date = datetime.strptime(rec.get("DateString"), "%d/%m/%Y").date()
        except Exception:
            continue

        if from_date <= rec_date <= to_date:
            if str(rec.get("Empcode")) == str(emp_code):
                filtered.append([
                    rec.get("Empcode", "-"),
                    rec.get("Name", "-"),
                    rec.get("DateString", "-"),
                    rec.get("INTime", "-"),
                    rec.get("OUTTime", "-"),
                    rec.get("WorkTime", "-"),
                    rec.get("Status", "-")
                ])

    if not filtered:
        return HttpResponse("No attendance records found.", status=404)

    buffer = BytesIO()
  
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=20,
        rightMargin=20,
        topMargin=60,
        bottomMargin=40
    )

    # ===== TABLE DATA =====
    data = [["EMP ID", "EMP NAME", "DATE", "IN TIME", "OUT TIME", "WORK HOURS", "STATUS"]] + filtered

    # 🔥 FULL WIDTH TABLE (IMPORTANT)
    page_width = landscape(A4)[0] - 40  # minus margins
    col_widths = [
        page_width * 0.12,
        page_width * 0.20,
        page_width * 0.14,
        page_width * 0.14,
        page_width * 0.14,
        page_width * 0.16,
        page_width * 0.10,
    ]

    table = Table(data, repeatRows=1, colWidths=col_widths)

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#09254C")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),

        ("ALIGN", (0, 0), (-1, -1), "CENTER"),

        # 🔥 MORE ROW SPACING
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),

        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),

        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),

        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.whitesmoke, colors.lightgrey]),
    ]))

    # ===== HEADER FUNCTION =====
    def add_header(canvas_obj, doc_obj):
        width, height = landscape(A4)

        canvas_obj.setFont("Helvetica-Bold", 16)
        canvas_obj.drawCentredString(width / 2, height - 30, "ATTENDANCE RECORDS")

    # ===== BUILD =====
    doc.build(
        [table],
        onFirstPage=add_header,
        onLaterPages=add_header,
        canvasmaker=NumberedCanvas
    )

    buffer.seek(0)

    response = HttpResponse(buffer, content_type="application/pdf")
    filename = f"Attendance_{emp_code}_{from_date_str}_to_{to_date_str}.pdf"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    return response

@login_required
def detailsview(request):
    # --- Fetch dynamic context data from API ---
    context_data = inout_punch_context(request)
    InOutPunchData = context_data.get("InOutPunchData", [])

    today = timezone.now().date()
    today_str = today.strftime('%d/%m/%Y')
    filter_type = request.GET.get('type', 'present')  # present | absent | late | all

    # Get all employees except admin/manager
    all_employees = Employee.objects.exclude(role__in=['admin', 'manager'])

    # --- Build punch mapping based on API data ---
    emp_punch = {}
    for record in InOutPunchData:
        empcode = record.get("Empcode")
        date_str = record.get("DateString")

        if date_str == today_str:
            emp_punch[empcode] = {
                'intime': record.get("INTime") or '',
                'outtime': record.get("OUTTime") or '',
                'status': record.get("Status") or '',
                'worktime': record.get("WorkTime") or '',
                'overtime': record.get("OverTime") or '',
                'breaktime': record.get("BreakTime") or '',
                'remark': record.get("Remark") or '',
                'late_in': record.get("Late_In") or '',
                'erl_out': record.get("Erl_Out") or '',
                'name': record.get("Name") or '',
            }

    # --- Init sets + result ---
    present_user_ids = set()
    absent_user_ids = set()
    late_user_ids = set()
    employee_data = []

    # --- Title ---
    if filter_type == 'present':
        title = 'Present Today'
    elif filter_type == 'absent':
        title = 'Absent Today'
    elif filter_type == 'late':
        title = 'Late Comers'
    else:
        title = 'All Employees'

    # --- SINGLE LOOP (optimized) ---
    for emp in all_employees:
        punches = emp_punch.get(emp.employee_code)

        intime = punches.get('intime') if punches else ''
        late_in = punches.get('late_in') if punches else ''

        is_present = False
        is_late = False

        if intime and intime.strip() not in ['', '00:00', '--:--']:
            present_user_ids.add(emp.id)
            is_present = True

            if late_in and late_in.strip() not in ['', '00:00', '--:--']:
                try:
                    h, m = map(int, late_in.split(':'))
                    if (h * 60 + m) > 0:
                        late_user_ids.add(emp.id)
                        is_late = True
                except Exception:
                    pass
        else:
            absent_user_ids.add(emp.id)

        # --- FILTER INSIDE LOOP ---
        include = (
            (filter_type == 'present' and is_present) or
            (filter_type == 'absent' and not is_present) or
            (filter_type == 'late' and is_late) or
            (filter_type == 'all')
        )

        if include:
            punches = punches or {}
            employee_data.append({
                'id': emp.id,
                'employee_code': emp.employee_code,
                'first_name': emp.first_name,
                'last_name': emp.last_name,
                'email': emp.email,
                'role': emp.role,
                'mobile_number': emp.mobile_number,
                'intime': punches.get('intime', 'N/A'),
                'outtime': punches.get('outtime', 'N/A'),
                'status': punches.get('status', ''),
                'worktime': punches.get('worktime', ''),
                'overtime': punches.get('overtime', ''),
                'breaktime': punches.get('breaktime', ''),
                'remark': punches.get('remark', ''),
                'late_in': punches.get('late_in', ''),
                'erl_out': punches.get('erl_out', ''),
                'name': punches.get('name', ''),
            })

    # --- Counts ---
    present_count = len(present_user_ids)
    absent_count = len(absent_user_ids)
    late_count = len(late_user_ids)
    total_count = all_employees.count()

    return render(request, 'detailsview.html', {
        'title': title,
        'date': today,
        'employees': employee_data,
        'type': filter_type,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'total_count': total_count,
    })

    

def parse_api_datetime(date_str, time_str):
    # If time is missing, invalid, blank, or '--:--'
    if not time_str or time_str.strip() in ["--:--", "", None]:
        return None

    # Normalize date formats  dd/mm/yyyy OR dd-mm-yyyy
    date_str = date_str.replace("-", "/")

    try:
        return timezone.make_aware(
            datetime.strptime(f"{date_str} {time_str}", "%d/%m/%Y %H:%M")
        )
    except ValueError:
        return None

        
@login_required
def emp_dashboard(request):

    auth_token = request.session.get('auth_token')
    if not auth_token:
        return redirect('login')

    try:
        user = request.user
    except Employee.DoesNotExist:
        return redirect('login')

    try:
        token = Token.objects.get(token=auth_token, user=user)
        if token.is_expired():
            return redirect('login')
    except Token.DoesNotExist:
        return redirect('login')

    # -------------------------------
    # DATE SETUP
    # -------------------------------
    today = date.today()
    from_date = request.GET.get("from_date")
    to_date = request.GET.get("to_date")

    try:
        if from_date and to_date:
            start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
            end_date = datetime.strptime(to_date, "%Y-%m-%d").date()
        else:
            end_date = today
            start_date = today - timedelta(days=6)
    except ValueError:
        end_date = today
        start_date = today - timedelta(days=6)

    if start_date > end_date:
        start_date, end_date = end_date, start_date

    selected_month = end_date.month
    selected_year = end_date.year

    # -------------------------------
    # API DATA (HARDENED CACHE LAYER)
    # -------------------------------
    from django.core.cache import cache

    emp_code = getattr(user, "employee_code", None)
    user_cache_key = None
    if emp_code and str(emp_code).strip():
        # Scoped by user, start, and end date for precision
        user_cache_key = f"emp_dash_derived_{str(emp_code).strip()}_{start_date}_{end_date}"

    # Try user-scoped derived cache first
    InOutPunchData = cache.get(user_cache_key) if user_cache_key else None

    if InOutPunchData is None:
        # Tier 2: Check global attendance cache
        global_data = cache.get("dashboard_api_data")

        def parse_cached_attendance_date(record):
            date_str = (record.get("DateString") or "").replace("-", "/")
            if not date_str:
                return None
            try:
                return datetime.strptime(date_str, "%d/%m/%Y").date()
            except ValueError:
                return None

        cached_dates = [
            parsed_date
            for parsed_date in (parse_cached_attendance_date(record) for record in (global_data or []))
            if parsed_date
        ]

        # Verify if global cache can satisfy the user's requested window
        if (
            global_data
            and cached_dates
            and start_date >= min(cached_dates)
            and end_date <= max(cached_dates)
        ):
            # DERIVE: Filter global data once and cache the subset for this user
            InOutPunchData = [
                rec for rec in global_data
                if str(rec.get("Empcode", "")).strip() == str(emp_code).strip()
            ]

            if user_cache_key:
                cache.set(user_cache_key, InOutPunchData, timeout=60)
        else:
            # Tier 3: Fallback to existing user-specific API fetch
            if not emp_code:
                InOutPunchData = []
            else:
                context_api = inout_punch_context(
                    request,
                    emp_code=emp_code,
                    from_date=start_date,
                    to_date=end_date
                )
                InOutPunchData = context_api.get("InOutPunchData", [])

    # -------------------------------
    # SERVICES
    # -------------------------------
    attendance_map = build_attendance_map(
        InOutPunchData,
        user.employee_code
    )

    holiday_queryset = get_all_holiday_dates()
    holiday_dates = build_holiday_date_set(holiday_queryset)

    attendance_data = generate_attendance_data(
        user,
        attendance_map,
        start_date,
        end_date,
        today,
        holiday_dates,
        parse_api_datetime
    )

    # -------------------------------
    # SELECTORS (DB)
    # -------------------------------
    task_counts = get_task_counts(user)
    total_tasks = task_counts["total"]
    completed_tasks = task_counts["completed"]
    incomplete_tasks = total_tasks - completed_tasks

    project_data = get_project_stats(user)

    leaves, approved = get_leave_data(user)
    leaves_taken = approved
    total_leaves = 30
    available_leaves = total_leaves - leaves_taken

    upcoming_holidays = get_upcoming_holidays(timezone.now().date())
    available_projects = get_available_projects_count()

    # -------------------------------
    # PROJECT STATS (LIGHT LOGIC)
    # -------------------------------
    project_stats = []

    for item in project_data:
        total_proj = item["total_proj"]

        if total_proj > 0:
            not_start_percent = round((item["not_started"] / total_proj) * 100, 2)
            in_progress_percent = round((item["in_progress"] / total_proj) * 100, 2)
            completed_percent = round((item["completed"] / total_proj) * 100, 2)
        else:
            not_start_percent = in_progress_percent = completed_percent = 0

        project_stats.append({
            "project": item["project__project_name"],
            "not_started": not_start_percent,
            "in_progress": in_progress_percent,
            "completed": completed_percent,
            "not_start_count": item["not_started"],
            "in_progress_count": item["in_progress"],
            "completed_count": item["completed"],
        })

    # -------------------------------
    # ENTRY TIME (O(1))
    # -------------------------------
    today_key1 = today.strftime("%d/%m/%Y")
    today_key2 = today.strftime("%d-%m-%Y")

    today_rec = attendance_map.get(today_key1) or attendance_map.get(today_key2)
    today_in_time = today_rec.get("INTime") if today_rec else ""
    entry_time = today_in_time if is_valid_time(today_in_time) else ""

    # -------------------------------
    # HOLIDAY LIST FORMAT
    # -------------------------------
    holiday_list = [
        {"name": h.holiday_name, "date": h.start_date.strftime("%d %b")}
        for h in upcoming_holidays
    ]

    # -------------------------------
    # DROPDOWNS
    # -------------------------------
    months = [(i, calendar.month_name[i]) for i in range(1, 13)]
    years = list(range(today.year - 5, today.year + 1))

    # -------------------------------
    # overdue tasks count
    # -------------------------------
    from django.utils.timezone import now
    today = now().date()

    overdue_tasks = Task.objects.filter(
        employee=request.user,
        due_date__lt=today,
        completed_at__isnull=True
    ).count()

    # -------------------------------
    # CONTEXT
    # -------------------------------
    context = {
        "attendance_data": json.dumps(attendance_data),
        "selected_month": selected_month,
        "selected_year": selected_year,
        "months": months,
        "years": years,
        "count": available_leaves,
        "leaves_used": leaves_taken,
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "incomplete_tasks": incomplete_tasks,
        "project_stats": json.dumps(project_stats),
        "approved": approved,
        "available_projects": available_projects,
        "entry_time": entry_time,
        "start_date": start_date,
        "end_date": end_date,
        "today": today,
        "upcoming_holidays": holiday_list,
        "employee": user,
        "shift": user.assigned_shift,
        'overdue_tasks': overdue_tasks,
    }

    return render(request, "emp_dashboard.html", context)



