from loginapp.models import Token
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from add_employee.models import Employee, Department, Holiday
from .forms import AttendanceFilterForm
from payroll.models import Salary, PayrollEditable
from django.shortcuts import render, get_object_or_404, redirect
from datetime import date, datetime, timedelta
from .models import Employee_Attendance
from dashboard_base.models import UserLoginHistory
from django.db.models.functions import Concat, Lower
from calendar import monthrange
import calendar
from django.template.loader import render_to_string
from django.db.models import Q, Value
from django.contrib import messages
from leaves.models import LeaveConfiguration
from django.db.models import Min, Max
import openpyxl
from openpyxl.utils import get_column_letter
from io import BytesIO
from django.utils import timezone
from decimal import Decimal
from etimeoffice.context_processors import inout_punch_context
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
from io import BytesIO
from payroll.views import attendance_summary
from payroll.views import get_present_days_from_etimeoffice
from payroll.views import get_active_payroll  # hardened payroll creation helper
from leaves.utils import get_monthly_approved_leaves
from django.conf import settings
from add_employee.utils import calculate_month_working_days

# Dynamic attendance filter using live API data
def get_filtered_attendance(request):
    """AJAX endpoint: Returns attendance filtered by emp_code and date range."""

    # --- Phase 2: AJAX-safe auth guard ---
    # Returns JSON so the frontend success callback receives attendance_data: []
    # instead of having a login-page HTML string silently injected.
    if not request.user.is_authenticated:
        return JsonResponse(
            {"attendance_data": [], "error": "Session expired"},
            status=401
        )

    from_date_str = request.GET.get("from_date")
    to_date_str = request.GET.get("to_date")

    try:
        from_date = datetime.strptime(from_date_str, "%Y-%m-%d").date()
        to_date = datetime.strptime(to_date_str, "%Y-%m-%d").date()
    except Exception:
        return JsonResponse({"error": "Invalid date range"}, status=400)

    # --- Phase 3: Ownership enforcement ---
    # Admins  may filter any employee.
    # All other roles are silently restricted to their own code so the
    # frontend UX (readonly self field) matches what the backend returns.
    user_role = (getattr(request.user, "role", "") or "").strip().lower()
    if user_role == "admin":
        emp_code = request.GET.get("employee_code") or None
    else:
        emp_code = getattr(request.user, "employee_code", None)

    api_data = inout_punch_context(
        request,
        emp_code=emp_code,
        from_date=from_date,
        to_date=to_date
    )
    all_records = api_data.get("InOutPunchData", [])

    filtered = []
    date_cache = {}

    for rec in all_records:
        ds = rec.get("DateString")
        if not ds:
            continue

        if ds in date_cache:
            rec_date = date_cache[ds]
        else:
            try:
                rec_date = datetime.strptime(ds, "%d/%m/%Y").date()
            except Exception:
                continue
            date_cache[ds] = rec_date

        if from_date <= rec_date <= to_date:
            if not emp_code or str(rec.get("Empcode")) == str(emp_code):
                filtered.append({
                    "Empcode": rec.get("Empcode"),
                    "Name": rec.get("Name"),
                    "DateString": rec.get("DateString"),
                    "INTime": rec.get("INTime"),
                    "OUTTime": rec.get("OUTTime"),
                    "WorkTime": rec.get("WorkTime"),
                    "Status": rec.get("Status"),
                })

    return JsonResponse({"attendance_data": filtered})
 
 
# Payslip View
def payslip_view(request):
    # --- Phase 2: AJAX-safe auth guard ---
    # This endpoint is called via $.ajax() and the success callback injects
    # raw HTML into #payslipContainer.  A @login_required redirect would
    # inject the full login page HTML into the container.  Return a plain
    # text 401 instead so the frontend shows a clean message.
    if not request.user.is_authenticated:
        return HttpResponse(
            "Session expired. Please refresh and login again.",
            status=401
        )

    # --- Phase 3: Ownership enforcement ---
    # Non-admin users are silently forced to their own employee_id so the
    # backend matches the readonly self-field the template already shows.
    user_role = (getattr(request.user, "role", "") or "").strip().lower()
    if user_role == "admin":
        employee_id = request.GET.get("employee_id")
    else:
        employee_id = request.user.id

    from_date_str = request.GET.get("from_date")
    to_date_str = request.GET.get("to_date")

    if not employee_id:
        return render(request, "payslip_view.html", {"error": "Employee ID missing."})

    employee = get_object_or_404(Employee, id=employee_id)
    today = timezone.now().date()
    month_param = request.GET.get("month")

    # -------------------------------------------------
    # DATE RANGE (used only for UI, not calculations)
    # -------------------------------------------------
    if from_date_str and to_date_str:
        try:
            from_date = datetime.strptime(from_date_str, "%Y-%m-%d").date()
            to_date = datetime.strptime(to_date_str, "%Y-%m-%d").date()
        except Exception:
            from_date = today.replace(day=1)
            to_date = today
    else:
        from_date = today.replace(day=1)
        to_date = today

    if month_param:
        try:
            dt = datetime.strptime(month_param, "%Y-%m")
            year = dt.year
            month = dt.month
        except Exception:
            year = today.year
            month = today.month
    else:
        year = today.year
        month = today.month

    # -------------------------------------------------
    # TOTAL WORKING DAYS (HOLIDAY CONFIG)
    # -------------------------------------------------
    week_off_days = getattr(settings, "WEEK_OFF_DAYS", 2)

    month_summary = calculate_month_working_days(
        year=year,
        month=month,
        week_off_days=week_off_days
    )

    working_days = month_summary["working_days"]

    # -------------------------------------------------
    # PRESENT DAYS (ETIMEOFFICE API — INTime BASED)
    # -------------------------------------------------
    present_days = get_present_days_from_etimeoffice(
        request=request,
        employee_code=employee.employee_code,
        year=year,
        month=month
    )

    # -------------------------------------------------
    # APPROVED LEAVES (MONTHLY)
    # -------------------------------------------------
    leaves = get_monthly_approved_leaves(
        employee=employee,
        year=year,
        month=month
    )

    # -------------------------------------------------
    # PAID DAYS & LOP DAYS
    # -------------------------------------------------
    lap_days = 0

    attendance = {
        "total_working": working_days,
        "present_days": present_days,
        "leaves": float(leaves),
        "lap_days": lap_days,
    }

    # -------------------------------------------------
    # PAYSLIP DATA
    # -------------------------------------------------
    # Phase 4: Replace bare PayrollEditable.objects.create() with the
    # hardened helper from payroll.views. It uses select_for_update inside
    # an atomic block to prevent duplicate row creation under concurrency.
    pay_period_month = date(year, month, 1)
    payroll = get_active_payroll(
        employee=employee,
        pay_period_month=pay_period_month,
        create_if_missing=True,
    )

    payslip = {
        "company_name": "Your Company Pvt Ltd",
        "office_address": "123 Main Street, Bangalore",
        "month": to_date.strftime("%B %Y"),
        "basic": payroll.basic,
        "hra": payroll.hra,
        "conveyance_allowance": payroll.conveyance_allowance,
        "medical_allowance": payroll.medical_allowance,
        "other_allowance": payroll.other_allowance,
        "pf": payroll.pf,
        "esi": payroll.esi,
        "pt": payroll.pt,
        "it": payroll.it,
        "other_deductions": payroll.other_deductions,
    }

    payslip["total_fixed"] = payroll.total_fixed
    payslip["total_deductions"] = payroll.total_deductions
    payslip["net_salary"] = payroll.net_salary

    return render(request, "payslip_view.html", {
        "employee": employee,
        "attendance": attendance,
        "payslip": payslip,
        "from_date": from_date,
        "to_date": to_date,
    })



@login_required
def reports(request):
    # Attendance data is now exclusively loaded via AJAX to improve page load speed.
    employees = list(Employee.objects.values(
        "id", "employee_code", "first_name", "last_name",
        "designation_name", "department", "join_date"
    ))

    return render(request, "filter_attendance.html", {
        "employees": employees,
    })
 
 

from reportlab.platypus import Paragraph
from reportlab.lib.styles import getSampleStyleSheet
@login_required
def download_payslip(request):
    month_param = request.GET.get("month")

    # --- Phase 3: Ownership enforcement ---
    # Non-admin users are silently forced to their own employee_id.
    user_role = (getattr(request.user, "role", "") or "").strip().lower()
    if user_role == "admin":
        employee_id = request.GET.get("employee_id")
    else:
        employee_id = request.user.id

    if not employee_id:
        return HttpResponse("Employee ID missing.", status=400)

    employee = get_object_or_404(Employee, id=employee_id)

    # -------------------------------
    # Month Handling
    # -------------------------------
    if month_param:
        try:
            dt = datetime.strptime(month_param, "%Y-%m")
        except ValueError:
            return HttpResponse("Invalid month format", status=400)
    else:
        dt = timezone.now()

    year = dt.year
    month = dt.month
    month_name = dt.strftime("%B %Y")

    # -------------------------------
    # ACTIVE PAYROLL
    # -------------------------------
    payroll = PayrollEditable.objects.filter(
        employee=employee,
        pay_period_month__year=year,
        pay_period_month__month=month,
        is_active=True
    ).order_by("-id").first()

    if not payroll:
        return HttpResponse("No payroll found for selected month", status=404)

    # -------------------------------
    # Currency Formatter
    # -------------------------------
    def money(v):
        return f"₹ {float(v):,.2f}"

    # -------------------------------
    # PDF Setup
    # -------------------------------
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)

    styles = getSampleStyleSheet()
    elements = []

    # -------------------------------
    # HEADER (LOGO + COMPANY)
    # -------------------------------
    header_data = [
        ["NITHISH SOFTWARE SOLUTIONS", f"Payslip: {month_name}"]
    ]

    header = Table(header_data, colWidths=[300, 240])
    header.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 14),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#1B3A6F")),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))

    elements.append(header)

    elements.append(Paragraph("<br/>", styles["Normal"]))

    # -------------------------------
    # EMPLOYEE DETAILS
    # -------------------------------
    emp_data = [
        ["Employee Name", f"{employee.first_name} {employee.last_name}"],
        ["Employee Code", employee.employee_code],
        ["Department", employee.department or "-"],
        ["Designation", employee.designation_name or "-"],
    ]

    emp_table = Table(emp_data, colWidths=[180, 360])
    emp_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.lightgrey),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
    ]))

    elements.append(emp_table)
    elements.append(Paragraph("<br/>", styles["Normal"]))

    # -------------------------------
    # SALARY TABLE
    # -------------------------------
    salary_data = [
        ["EARNINGS", "AMOUNT", "DEDUCTIONS", "AMOUNT"],

        ["Basic", money(payroll.basic), "PF", money(payroll.pf)],
        ["HRA", money(payroll.hra), "ESI", money(payroll.esi)],
        ["Conveyance", money(payroll.conveyance_allowance), "PT", money(payroll.pt)],
        ["Medical", money(payroll.medical_allowance), "IT", money(payroll.it)],
        ["Other Allowance", money(payroll.other_allowance), "Other", money(payroll.other_deductions)],

        ["TOTAL", money(payroll.total_fixed), "TOTAL", money(payroll.total_deductions)],
    ]

    table = Table(salary_data, colWidths=[150, 120, 150, 120])

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3766")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),

        ("BACKGROUND", (0, -1), (1, -1), colors.lightgreen),
        ("BACKGROUND", (2, -1), (3, -1), colors.pink),

        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
    ]))

    elements.append(table)
    elements.append(Paragraph("<br/>", styles["Normal"]))

    # -------------------------------
    # NET SALARY HIGHLIGHT BAR
    # -------------------------------
    net = Table([
        ["NET SALARY", money(payroll.net_salary)]
    ], colWidths=[300, 240])

    net.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#1B3A6F")),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))

    elements.append(net)
    elements.append(Paragraph("<br/><br/>", styles["Normal"]))

    # -------------------------------
    # SIGNATURES
    # -------------------------------
    sign_table = Table([
        ["Employee Signature", "", "Authorized Signature"]
    ], colWidths=[200, 140, 200])

    sign_table.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (0, 0), 1, colors.black),
        ("LINEABOVE", (2, 0), (2, 0), 1, colors.black),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))

    elements.append(sign_table)

    elements.append(Paragraph("<br/>", styles["Normal"]))

    # -------------------------------
    # FOOTER
    # -------------------------------
    elements.append(Paragraph(
        "This is a system-generated payslip and does not require signature.",
        styles["Italic"]
    ))

    # Build PDF
    doc.build(elements)

    buffer.seek(0)

    filename = f"Payslip_{employee.employee_code}_{month_name}.pdf"
    response = HttpResponse(buffer, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    return response

from reportlab.pdfgen import canvas
from reportlab.pdfgen import canvas
from collections import defaultdict
from reportlab.platypus import Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        canvas.Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(total_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def draw_page_number(self, page_count):
        width, height = landscape(A4)

        # Header Title
        self.setFont("Helvetica-Bold", 18)
        self.drawCentredString(width / 2, height - 40, "ATTENDANCE RECORDS")

        # Page Number (Bottom Right)
        self.setFont("Helvetica", 9)
        text = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(width - 20, 20, text)

# Phase 1: @login_required — called via window.open(), redirect is safe.
@login_required
def download_attendance_pdf(request):
    """Download filtered employee attendance as PDF."""
    from_date_str = request.GET.get("from_date")
    to_date_str = request.GET.get("to_date")

    try:
        from_date = datetime.strptime(from_date_str, "%Y-%m-%d").date()
        to_date = datetime.strptime(to_date_str, "%Y-%m-%d").date()
    except Exception:
        return HttpResponse("Invalid date format", status=400)

    # --- Phase 3: Ownership enforcement ---
    # Non-admin users are silently restricted to their own attendance data.
    user_role = (getattr(request.user, "role", "") or "").strip().lower()
    if user_role == "admin":
        emp_code = request.GET.get("employee_code") or None
    else:
        emp_code = getattr(request.user, "employee_code", None)

    # Phase 5: Bug fix — pass emp_code and date range explicitly.
    # Previously called inout_punch_context(request) with no arguments,
    # which silently fetched ALL employees for the default 30-day window,
    # causing wrong exports when the user requested a custom range.
    api_data = inout_punch_context(
        request,
        emp_code=emp_code,
        from_date=from_date,
        to_date=to_date,
    ).get("InOutPunchData", [])
    filtered = []
 
    for rec in api_data:
        try:
            rec_date = datetime.strptime(rec.get("DateString"), "%d/%m/%Y").date()
        except Exception:
            continue
 
        if from_date <= rec_date <= to_date:
            if not emp_code or str(rec.get("Empcode")) == str(emp_code):
                filtered.append([
                    rec.get("Empcode", "-"),
                    rec.get("Name", "-"),
                    rec.get("DateString", "-"),
                    rec.get("INTime", "-"),
                    rec.get("OUTTime", "-"),
                    rec.get("WorkTime", "-"),
                    rec.get("Status", "-")
                ])

    from collections import defaultdict

    monthly_data = defaultdict(list)

    for row in filtered:
        date_obj = datetime.strptime(row[2], "%d/%m/%Y")  # DATE column
        month_key = date_obj.strftime("%B %Y")  # Example: February 2026
        monthly_data[month_key].append(row)
 
    if not filtered:
        return HttpResponse("No attendance records found.", status=404)
 
    # Generate PDF
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4))

    page_width, _ = landscape(A4)
    usable_width = page_width - doc.leftMargin - doc.rightMargin
    styles = getSampleStyleSheet()
    elements = []
    
    months = sorted(monthly_data, key=lambda x: datetime.strptime(x, "%B %Y"))

    for i, month in enumerate(months):
        month_text = month.upper()

        elements.append(Paragraph(f"<b>{month_text}</b>", styles["Heading2"]))
        elements.append(Spacer(1, 10))

        data = [["EMP ID", "EMP NAME", "DATE", "IN TIME", "OUT TIME", "WORK HOURS", "STATUS"]] + monthly_data[month]

        table = Table(
            data,
            repeatRows=1,
            colWidths=[
                usable_width * 0.10,
                usable_width * 0.20,
                usable_width * 0.12,
                usable_width * 0.12,
                usable_width * 0.12,
                usable_width * 0.18,
                usable_width * 0.16,
            ],
            rowHeights=[30] + [26] * (len(data) - 1)
        )

        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3766")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.lightgrey]),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]))

        elements.append(table)

        # ✅ add space ONLY if not last month
        if i != len(months) - 1:
            elements.append(Spacer(1, 20))

 
    doc.build(elements, canvasmaker=NumberedCanvas)
    buffer.seek(0)
 
    response = HttpResponse(buffer, content_type="application/pdf")
    filename = f"Attendance_{emp_code or 'All'}_{from_date_str}_to_{to_date_str}.pdf"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response

