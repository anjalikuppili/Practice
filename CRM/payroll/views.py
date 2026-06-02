import calendar
import csv
import json
import logging
import os
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from collections import defaultdict
from io import BytesIO

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import (
    CharField,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Value,
)
from django.db.models.functions import Cast, Concat
from django.http import HttpResponse, HttpRequest, JsonResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

from add_employee.models import Employee, Holiday
from add_employee.utils import calculate_month_working_days
from core.decorators import admin_required
from etimeoffice.context_processors import inout_punch_context
from leaves.models import Leave, LeaveConfiguration
from leaves.utils import get_monthly_approved_leaves, get_paid_leave_summary
from loginapp.models import Token

from .cache_utils import get_cached_punch_data, set_cached_punch_data
from .models import PayrollEditable, Salary
from .utils.payroll_calculator import calculate_day, calculate_monthly

logger = logging.getLogger(__name__)


def parse_payroll_month(raw_month):
    """
    Standardizes 'YYYY-MM' or 'MMM' string parsing into a date object (1st of month).
    Returns (year, month) or defaults to current month on failure.
    """
    today = date.today()
    if not raw_month:
        return today.year, today.month

    try:
        if "-" in str(raw_month):
            y, m = map(int, raw_month.split("-"))
            return y, m
        else:
            # Handle month names if passed
            month_name = str(raw_month).capitalize()[:3]
            m = list(calendar.month_abbr).index(month_name)
            return today.year, m
    except (ValueError, IndexError, TypeError):
        return today.year, today.month


PAYROLL_REQUIRED_DECIMAL_FIELDS = (
    "earning_salary",
    "basic",
    "hra",
    "conveyance_allowance",
    "medical_allowance",
    "other_allowance",
    "total_fixed",
    "net_salary",
    "pf",
    "esi",
    "pt",
    "it",
    "other_deductions",
    "total_deductions",
    "early_logout_deductions",
    "leave_deductions",
)

PAYROLL_REQUIRED_TEXT_FIELDS = (
    "company_name",
    "office_address",
    "bank_name",
    "account_number",
    "ifsc_code",
    "uan_number",
    "esi_number",
)

PAYROLL_REQUIRED_POST_FIELDS = (
    *PAYROLL_REQUIRED_DECIMAL_FIELDS,
    *PAYROLL_REQUIRED_TEXT_FIELDS,
)


def build_payroll_snapshot(employee):
    return {
        "basic": employee.basic_salary or Decimal("0.00"),
        "hra": employee.hra or Decimal("0.00"),
        "conveyance_allowance": employee.conveyance_allowance or Decimal("0.00"),
        "medical_allowance": employee.medical_allowance or Decimal("0.00"),
        "other_allowance": employee.other_allowance or Decimal("0.00"),
        "bank_name": employee.bank_name or "",
        "account_number": employee.account_number or "",
        "ifsc_code": employee.ifsc_code or "",
        "uan_number": employee.uan_number or "",
        "esi_number": employee.esi_number or "",
    }


def get_active_payroll(employee, pay_period_month, create_if_missing=False):
    active_payrolls = PayrollEditable.objects.filter(
        employee=employee,
        pay_period_month=pay_period_month,
        is_active=True,
    ).order_by("-version", "-id")

    active_count = active_payrolls.count()
    if active_count > 1:
        logger.error(
            "Multiple active payroll records found for employee=%s month=%s",
            employee.pk,
            pay_period_month,
        )
        raise PayrollEditable.MultipleObjectsReturned(
            f"Multiple active payroll records found for employee {employee.pk} and month {pay_period_month}"
        )

    payroll = active_payrolls.first()
    if payroll or not create_if_missing:
        return payroll

    # Harden creation with atomic re-check
    with transaction.atomic():
        # Re-fetch with lock
        existing = PayrollEditable.objects.select_for_update().filter(
            employee=employee,
            pay_period_month=pay_period_month,
            is_active=True
        ).first()

        if existing:
            return existing

        return PayrollEditable.objects.create(
            employee=employee,
            pay_period_month=pay_period_month,
            pay_period=f"Pay Slip for {pay_period_month.strftime('%b %Y')}",
            version=1,
            is_active=True,
            is_locked=False,
            **build_payroll_snapshot(employee),
        )


def validate_required_payroll_fields(data):
    missing_fields = [field for field in PAYROLL_REQUIRED_POST_FIELDS if field not in data]
    if missing_fields:
        raise ValueError(f"Missing payroll fields: {', '.join(missing_fields)}")


def get_motivation_line():
    messages = [
        "Not bad - could be better.",
        "System says you're doing okay.",
        "Minor dents, still moving forward.",
        "Payroll survived. You did too.",
        "Decent month. The spreadsheet approves.",
        "Could be worse. Could be Monday.",
        "Numbers checked in. Motivation pending.",
        "Looks like a steady month overall.",
        "Not bad — a few tweaks could improve next cycle.",
        "Consistency is getting there.",
        "System says: you're doing okay ",
        "A calm month with small adjustments needed.",
        "Nothing unusual — just keep it balanced.",
        "A little optimization can go a long way.",
        "This month had some movement, not too bad.",
        "Stable performance with room to refine.",
        "You're somewhere in the middle — that's fine.",
        "Not perfect, not bad — just real.",
        "Small gaps today, better results tomorrow.",
        "The numbers are talking — keep listening.",
        "You're closer to better than it looks.",
        "Minor deductions, major potential.",
        "Progress is visible, even if small.",
        "Nothing dramatic — just normal workflow.",
        "Some cuts happened, but recoverable.",
        "Steady effort beats sudden spikes.",
        "You're on track, just not at full speed yet.",
        "It’s a ‘could be better’ kind of month.",
        "Not chaotic, not perfect — just human.",
        "A decent cycle with minor dents.",
        "System analysis: improvement possible ",
        "You’re not far from a clean month."
    ]
    return random.choice(messages)


def parse_punch_date_safe(date_str):
    normalized = (date_str or "").replace("-", "/")
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(normalized, fmt)
        except Exception:
            continue
    return datetime.min


def get_payroll_attendance_bundle(request, employee_code, year, month):
    """
    Consolidates attendance processing into a single pass per request.
    Reduces redundant loops, repeated date parsing, and re-counting.
    """
    if not hasattr(request, "_payroll_attendance_bundles"):
        request._payroll_attendance_bundles = {}

    key = (employee_code, year, month)
    if key in request._payroll_attendance_bundles:
        return request._payroll_attendance_bundles[key]

    start_date = date(year, month, 1)
    end_date = date(year, month, calendar.monthrange(year, month)[1])

    # Level 1-3 cache reuse happens here
    punch_data = fetch_punch_data(request, employee_code, start_date, end_date)

    present_count = 0
    grouped = defaultdict(list)

    # SINGLE PASS for counting and grouping
    for record in punch_data:
        ds = record.get("DateString")
        rd = parse_punch_date_safe(ds).date() if ds else None
        
        # SAFE REUSE: Attach parsed date object to the record dictionary
        record["record_date"] = rd
        
        if rd and start_date <= rd <= end_date:
            grouped[ds].append(record)
            # Present check (Parity with original logic)
            if record.get("INTime", "").strip() != "--:--":
                present_count += 1

    # Preserve exact sorting semantics
    ordered_records = sorted(
        [recs[-1] for recs in grouped.values()],
        key=lambda r: r["record_date"]
    )

    bundle = {
        "punch_data": punch_data,
        "ordered_records": ordered_records,
        "present_count": present_count,
    }

    request._payroll_attendance_bundles[key] = bundle
    return bundle


def fetch_punch_data(request, employee_code, from_date, to_date):
    """
    Three-level attendance punch data lookup:
      1. Request-level cache  — zero DB/network cost for same-request reuse.
      2. Redis cache          — short-TTL (ATTENDANCE_PUNCH_TTL seconds) to
                               avoid repeated external API calls across requests.
      3. External API call    — fallback; result is written to both caches
                               ONLY when non-empty (avoids sticky-failure
                               cache poisoning during outages).
    """
    # --- Level 1: request-level cache ---
    if not hasattr(request, "_attendance_punch_cache"):
        request._attendance_punch_cache = {}

    req_key = (
        employee_code,
        from_date.isoformat(),
        to_date.isoformat(),
    )

    if req_key in request._attendance_punch_cache:
        return request._attendance_punch_cache[req_key]

    # --- Level 2: Redis cache ---
    redis_hit = get_cached_punch_data(employee_code, from_date, to_date)
    if redis_hit is not None:
        # Populate request-level cache so subsequent calls in this request
        # are free.
        request._attendance_punch_cache[req_key] = redis_hit
        logger.debug(
            "Redis punch cache HIT: employee=%s %s→%s (records=%d)",
            employee_code, from_date, to_date, len(redis_hit),
        )
        return redis_hit

    # --- Level 3: External API call ---
    api_request = HttpRequest()
    api_request.method = "GET"
    api_request.GET = QueryDict(mutable=True)
    api_request.GET.update({
        "emp_code": employee_code or "__missing_employee_code__",
        "from_date": from_date.strftime("%Y-%m-%d"),
        "to_date": to_date.strftime("%Y-%m-%d"),
    })

    start_time = timezone.now()
    api_ctx = inout_punch_context(
        api_request,
        emp_code=employee_code,
        from_date=from_date,
        to_date=to_date,
    )
    duration = (timezone.now() - start_time).total_seconds()

    if duration > 2.0:
        logger.warning(
            "Slow punch data fetch: %ss for employee %s (%s to %s)",
            duration, employee_code, from_date, to_date,
        )

    punch_data = api_ctx.get("InOutPunchData", [])

    results = [
        record for record in punch_data
        if record and record.get("Empcode") == employee_code
    ]

    # Write to Redis ONLY on a valid, non-empty result.
    # Empty results (API outage / missing employee) are NOT cached to
    # prevent sticky-failure cache poisoning.
    set_cached_punch_data(employee_code, from_date, to_date, results)

    # Populate request-level cache regardless (empty is fine here — it
    # prevents redundant external calls within the same HTTP request).
    request._attendance_punch_cache[req_key] = results
    return results


def compute_monthly_deductions(request, employee, year, month):
    pay_period_month = date(year, month, 1)
    days_in_month = calendar.monthrange(year, month)[1]
    from_date = pay_period_month
    to_date = date(year, month, days_in_month)

    payroll = get_active_payroll(employee, pay_period_month)
    basic_salary = to_decimal(
        getattr(payroll, "basic", None)
        if payroll
        else getattr(employee, "basic_salary", 0)
    )
    daily_salary = basic_salary / Decimal(days_in_month) if days_in_month else Decimal("0")

    bundle = get_payroll_attendance_bundle(request, employee.employee_code, year, month)
    ordered_records = bundle["ordered_records"]

    employee_name = f"{employee.first_name} {employee.last_name}".strip()
    records_with_calc = []
    for record in ordered_records:
        try:
            # calculate_day now uses record.get("record_date") if present
            calc = calculate_day(record, employee, daily_salary)
        except Exception as exc:
            calc = {"status": "ERR", "cut": Decimal("0"), "reason": str(exc)}

        records_with_calc.append({
            "raw": record,
            "calc": calc,
            "date": record.get("DateString"),
            "in": record.get("INTime"),
            "out": record.get("OUTTime"),
            "employee_name": employee_name,
            "employee_code": employee.employee_code,
        })

    monthly = calculate_monthly(employee, records_with_calc, daily_salary)

    return {
        "records": monthly.get("records", []),
        "total_cut": to_decimal(monthly.get("total_cut", 0) or 0),
        "early_logout_total": to_decimal(monthly.get("early_logout_total", 0) or 0),
        "absent_days": monthly.get("absent_days", 0),
        "daily_salary": daily_salary,
    }


def calculate_payroll_totals(payroll, monthly):
    early_logout_deductions = to_decimal(monthly["early_logout_total"])
    attendance_deductions = to_decimal(monthly["total_cut"]) - early_logout_deductions
    total_deductions = sum([
        payroll.pf or Decimal("0.00"),
        payroll.esi or Decimal("0.00"),
        payroll.pt or Decimal("0.00"),
        payroll.it or Decimal("0.00"),
        payroll.other_deductions or Decimal("0.00"),
        attendance_deductions,
        early_logout_deductions,
    ], Decimal("0.00"))
    net_salary = to_decimal(payroll.total_earnings or payroll.total_fixed or 0) - total_deductions

    return {
        "early_logout_deductions": early_logout_deductions,
        "attendance_deductions": attendance_deductions,
        "total_deductions": total_deductions,
        "net_salary": net_salary,
    }

def snapshot_and_lock_payroll(request, payroll):
    with transaction.atomic():
        # Lock the row and re-verify state
        payroll = PayrollEditable.objects.select_for_update().get(pk=payroll.pk)

        if payroll.is_locked:
            raise ValueError("Payroll already locked.")

        monthly = compute_monthly_deductions(
            request,
            payroll.employee,
            payroll.pay_period_month.year,
            payroll.pay_period_month.month,
        )
        live_deduction_values = calculate_payroll_totals(payroll, monthly)

        payroll.early_logout_deductions = live_deduction_values["early_logout_deductions"]
        payroll.leave_deductions = live_deduction_values["attendance_deductions"]
        payroll.total_deductions = sum([
            payroll.pf or Decimal("0.00"),
            payroll.esi or Decimal("0.00"),
            payroll.pt or Decimal("0.00"),
            payroll.it or Decimal("0.00"),
            payroll.other_deductions or Decimal("0.00"),
            payroll.early_logout_deductions or Decimal("0.00"),
            payroll.leave_deductions or Decimal("0.00"),
        ], Decimal("0.00"))
        payroll.net_salary = to_decimal(payroll.total_fixed or 0) - payroll.total_deductions
        payroll.is_locked = True
        payroll.save()


def to_decimal(value):
    try:
        return Decimal(str(value).strip()) if str(value).strip() else Decimal("0")
    except Exception:
        return Decimal("0")


@login_required
@admin_required
@require_POST
def submit_payslip(request):
    if request.method == "POST":
        # process payslip data from request.POST or request.body
        return JsonResponse({"status": "success", "message": "Payslip submitted"})
    return JsonResponse({"status": "error", "message": "Invalid request method"}, status=400)
    



    
@login_required
def get_payslip_data(request, employee_id):
    if getattr(request.user, 'role', '') != 'admin' and request.user.id != int(employee_id):
        return JsonResponse({"status": "error", "message": "Permission denied"}, status=403)
    try:
        emp = Employee.objects.get(id=employee_id)
        return JsonResponse({
            "employee_code": emp.employee_code,
            "full_name": f"{emp.first_name} {emp.last_name}",
            "designation": emp.designation,
            "department": emp.department,
            "join_date": emp.join_date.strftime('%Y-%m-%d')
        })
    except Employee.DoesNotExist:
        return JsonResponse({"error": "Employee not found"}, status=404)


@login_required
@admin_required
def payroll_list_view(request):

    search_query = request.GET.get('search', '').strip()
    raw_month_filter = request.GET.get('month', '').strip()

    today = date.today()
    raw_month_filter = request.GET.get('month', '').strip()
    year, month = parse_payroll_month(raw_month_filter)
    
    # Update raw_month_filter to standard YYYY-MM if it was empty or different
    if not raw_month_filter:
        raw_month_filter = f"{year}-{month:02d}"

    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])

    # -------------------------
    # BASE QUERY
    # -------------------------
    employees = Employee.objects.exclude(
        role__in=['admin', 'manager']
    ).filter(
        join_date__lte=last_day
    )

    # -------------------------
    # SEARCH
    # -------------------------
    if search_query:
        if search_query.isdigit():
            employees = employees.filter(
                Q(employee_code=int(search_query)) |
                Q(id=int(search_query))
            )
        else:
            employees = employees.filter(
                Q(first_name__icontains=search_query) |
                Q(last_name__icontains=search_query) |
                Q(department__icontains=search_query) |
                Q(designation__icontains=search_query)
            )

    

    # -------------------------
    #  PAGINATION FIRST 
    # -------------------------
    employees = employees.order_by("id")
    paginator = Paginator(employees, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # -------------------------
    # BULK PAYROLL FETCH (OPTIMIZED)
    # -------------------------
    selected_period = date(year, month, 1)

    page_employee_ids = [emp.id for emp in page_obj]

    payrolls = (
        PayrollEditable.objects
        .filter(
            employee_id__in=page_employee_ids,
            pay_period_month=selected_period,
            is_active=True
        )
        .order_by("employee_id", "-version", "-id")
    )

    latest_map = {}

    for p in payrolls:
        if p.employee_id not in latest_map:
            latest_map[p.employee_id] = p.id
    
    for emp in page_obj:
        emp.latest_payroll_id = latest_map.get(emp.id)

    # -------------------------
    # ATTENDANCE ONLY FOR PAGE
    # -------------------------
    week_off_days = getattr(settings, "WEEK_OFF_DAYS", 2)

   

    # -------------------------
    # CONTEXT
    # -------------------------
    month_label = date(year, month, 1).strftime("%B %Y")

    context = {
        "employees": page_obj,
        "page_obj": page_obj,
        "search_query": search_query,
        "month_filter": raw_month_filter,
        "raw_month_filter": raw_month_filter,
        "month_label": month_label,
    }

    return render(request, "payroll_list.html", context)

def payslip_view(request, employee_id):

    try:
        employee = get_object_or_404(Employee, id=employee_id)
        payroll = PayrollEditable.objects.filter(employee=employee,is_active=True).last()
        if not payroll:
            return JsonResponse({'error': 'No payroll found.'}, status=404)
        data = {
            'employee_id': employee.employee_code,
            'employee_name': employee.full_name,
            'designation': employee.designation,
            'department': employee.department,

            'basic_salary': payroll.basic,
            'hra': payroll.hra,
            'other_allowances': payroll.other_allowance,
            'total_fixed': payroll.total_fixed,

            'pf': payroll.pf,
            'esi': payroll.esi,
            'pt': payroll.pt,
            'it': payroll.it,
            'other_deductions': payroll.other_deductions,
            'total_deductions': payroll.total_deductions,
            'net_salary': payroll.net_salary,
        }
        return JsonResponse(data)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@login_required
def payslip_detail(request, employee_id):
    fast_mode = request.GET.get("mode") == "modal"

    employee = get_object_or_404(Employee, id=employee_id)

    role = getattr(request.user, "role", "employee")

    if role == "admin":
        next_url = reverse("payroll_list")  # /payroll
    elif role == "tele_caller":
        next_url = reverse("telecaller_payslip")  # /telecaller-payslip/
    else:
        next_url = reverse("employee_payslip")  # /employee-payslip/

    # ---------- MONTH HANDLING ----------
    raw_month = (
        request.POST.get("pay_period")
        if request.method == "POST"
        else request.GET.get("month")
    )

    year, month = parse_payroll_month(raw_month)
    pay_period_month = date(year, month, 1)

    monthly_approved_leaves = get_monthly_approved_leaves(
        employee=employee,
        year=pay_period_month.year,
        month=pay_period_month.month
    )

    leave_summary = get_paid_leave_summary(
        employee=employee,
        as_of_date=pay_period_month,
        monthly_quota=1,
        yearly_quota=12
    )

    paid_used_this_month = Decimal(str(leave_summary["paid_used_this_month"]))
    monthly_approved_leaves = Decimal(str(monthly_approved_leaves))

    # ---------- GET OR CREATE PAYROLL ----------
    try:
        payroll = get_active_payroll(
            employee=employee,
            pay_period_month=pay_period_month,
            create_if_missing=True,
        )
    except PayrollEditable.MultipleObjectsReturned as exc:
        if request.method == "POST":
            return JsonResponse({"status": "error", "message": str(exc)}, status=409)
        return HttpResponse(str(exc), status=409)

    days_in_month = calendar.monthrange(
        pay_period_month.year,
        pay_period_month.month
    )[1]

    basic_salary = to_decimal(payroll.basic or 0)
    daily_salary = basic_salary / Decimal(days_in_month)

    # ---------- FORMATTING ----------
    formatted_period = f"Pay Slip for {pay_period_month.strftime('%b %Y')}"
    half_day = daily_salary / 2

    # ---------- POST SAVE ----------
    if request.method == "POST":

        if role != "admin":
            return JsonResponse({"status": "error", "message": "Permission denied"}, status=403)

        if not payroll.is_active:
            return JsonResponse({
                "status": "error",
                "message": "Cannot edit inactive payroll"
            }, status=400)

        if payroll.is_locked:
            return JsonResponse({
                "status": "error",
                "message": "Payroll already locked (paid)"
            }, status=400)

        try:
            with transaction.atomic():
                # 1. LOCK the current row to prevent simultaneous edits
                locked_payroll = PayrollEditable.objects.select_for_update().get(id=payroll.id)

                # 2. Authoritative check inside transaction
                if locked_payroll.is_locked:
                    return JsonResponse({
                        "status": "error",
                        "message": "Payroll already locked (paid) - edit blocked"
                    }, status=400)

                validate_required_payroll_fields(request.POST)

                # 3. Handle deactivation with integrity check
                active_qs = PayrollEditable.objects.select_for_update().filter(
                    employee=locked_payroll.employee,
                    pay_period_month=locked_payroll.pay_period_month,
                    is_active=True
                )
                
                active_count = active_qs.count()
                if active_count > 1:
                    logger.error(
                        "CRITICAL: Data corruption detected for employee %s, month %s. %s active rows found.",
                        locked_payroll.employee_id, locked_payroll.pay_period_month, active_count
                    )
                
                active_qs.update(is_active=False)

                # 4. Create new version
                new_payroll = PayrollEditable.objects.create(
                    employee=locked_payroll.employee,
                    pay_period_month=locked_payroll.pay_period_month,
                    pay_period=locked_payroll.pay_period,
                    version=(locked_payroll.version or 1) + 1,
                    is_active=True,
                    is_locked=locked_payroll.is_locked,
                    company_name=request.POST["company_name"],
                    office_address=request.POST["office_address"],
                    earning_salary=to_decimal(request.POST["earning_salary"]),
                    basic=to_decimal(request.POST["basic"]),
                    hra=to_decimal(request.POST["hra"]),
                    conveyance_allowance=to_decimal(request.POST["conveyance_allowance"]),
                    medical_allowance=to_decimal(request.POST["medical_allowance"]),
                    other_allowance=to_decimal(request.POST["other_allowance"]),
                    total_fixed=to_decimal(request.POST["total_fixed"]),
                    net_salary=to_decimal(request.POST["net_salary"]),
                    bank_name=request.POST.get("bank_name", ""),
                    account_number=request.POST.get("account_number", ""),
                    ifsc_code=request.POST.get("ifsc_code", ""),
                    uan_number=request.POST.get("uan_number", ""),
                    esi_number=request.POST.get("esi_number", ""),
                    pf=to_decimal(request.POST["pf"]),
                    esi=to_decimal(request.POST["esi"]),
                    pt=to_decimal(request.POST["pt"]),
                    it=to_decimal(request.POST["it"]),
                    other_deductions=to_decimal(request.POST["other_deductions"]),
                    total_deductions=to_decimal(request.POST["total_deductions"]),
                    early_logout_deductions=to_decimal(request.POST["early_logout_deductions"]),
                    leave_deductions=to_decimal(request.POST["leave_deductions"]),
                )

                payroll = new_payroll

            return JsonResponse({
                "status": "success",
                "message": "Payroll saved successfully.",
                "fields": {
                    "early_logout_deductions": str(payroll.early_logout_deductions),
                },
            })

        except Exception as e:
            return JsonResponse({"status": "error", "message": str(e)}, status=500)

    today = date.today()
    current_month = date(today.year, today.month, 1)

    if payroll.is_locked:
        early_logout_deductions = to_decimal(payroll.early_logout_deductions or 0)
        attendance_deductions = to_decimal(payroll.leave_deductions or 0)
        total_deductions = to_decimal(payroll.total_deductions or 0)
        net_salary = to_decimal(payroll.net_salary or 0)

        if fast_mode:
            attendance = {
                "total_working": 0,
                "present_days": 0,
                "leaves": 0,
                "lap_days": 0,
            }
        else:
            week_off_days = getattr(settings, "WEEK_OFF_DAYS", 2)
            attendance = attendance_summary(
                request,
                employee,
                pay_period_month.year,
                pay_period_month.month,
                week_off_days
            )
    elif pay_period_month < current_month:
        snapshot_and_lock_payroll(request, payroll)
        payroll.refresh_from_db()

        early_logout_deductions = to_decimal(payroll.early_logout_deductions or 0)
        attendance_deductions = to_decimal(payroll.leave_deductions or 0)
        total_deductions = to_decimal(payroll.total_deductions or 0)
        net_salary = to_decimal(payroll.net_salary or 0)

        if fast_mode:
            attendance = {
                "total_working": 0,
                "present_days": 0,
                "leaves": 0,
                "lap_days": 0,
            }
        else:
            week_off_days = getattr(settings, "WEEK_OFF_DAYS", 2)
            attendance = attendance_summary(
                request,
                employee,
                pay_period_month.year,
                pay_period_month.month,
                week_off_days
            )
    elif fast_mode:
        early_logout_deductions = Decimal("0.00")
        attendance_deductions = Decimal("0.00")
        total_deductions = Decimal("0.00")
        net_salary = Decimal("0.00")
        attendance = {
            "total_working": 0,
            "present_days": 0,
            "leaves": 0,
            "lap_days": 0,
        }
    else:
        #  Request-level cache (prevents duplicate calls in same request)
        if not hasattr(request, "_payroll_live_cache"):
            request._payroll_live_cache = {}

        cache_key = f"{employee.id}-{pay_period_month}"

        if cache_key not in request._payroll_live_cache:
            monthly = compute_monthly_deductions(
                request,
                employee,
                pay_period_month.year,
                pay_period_month.month,
            )
            request._payroll_live_cache[cache_key] = calculate_payroll_totals(payroll, monthly)

        live_deduction_values = request._payroll_live_cache[cache_key]

        early_logout_deductions = live_deduction_values["early_logout_deductions"]
        attendance_deductions = live_deduction_values["attendance_deductions"]
        total_deductions = live_deduction_values["total_deductions"]
        net_salary = live_deduction_values["net_salary"]

        week_off_days = getattr(settings, "WEEK_OFF_DAYS", 2)
        attendance = attendance_summary(
            request,
            employee,
            pay_period_month.year,
            pay_period_month.month,
            week_off_days
        )
    template_name = "payslip_detail.html"


    return render(request, template_name, {
        "payslip": payroll,
        "employee": employee,
        "employee_id": employee_id,
        "month": pay_period_month.strftime("%Y-%m"),
        "formatted_period": formatted_period,
        "attendance": attendance,
        "approved_leaves": monthly_approved_leaves,
        "early_logout_deductions": early_logout_deductions,
        "attendance_deductions": attendance_deductions,
        "total_deductions": total_deductions,
        "net_salary": net_salary,
        "role": role,
        "next_url": next_url,
        "half_day": half_day,
        "motivation_line": get_motivation_line(),
    })

@login_required
def get_payroll_data(request, employee_id):
    if getattr(request.user, 'role', '') != 'admin' and request.user.id != int(employee_id):
        return JsonResponse({"status": "error", "message": "Permission denied"}, status=403)
    try:
        employee = Employee.objects.get(id=employee_id)
        raw_month = request.GET.get('month')
        
        year, month = parse_payroll_month(raw_month)
        pay_period_month = date(year, month, 1)

        payroll = get_active_payroll(
            employee=employee,
            pay_period_month=pay_period_month,
            create_if_missing=True,
        )
        data = {
            "company_name": payroll.company_name,
            "office_address": payroll.office_address,
            "pay_period": payroll.pay_period,
            "basic": str(payroll.basic),
            "hra": str(payroll.hra),
            "conveyance_allowance": str(payroll.conveyance_allowance),
            "medical_allowance": str(payroll.medical_allowance),
            "other_allowance": str(payroll.other_allowance),
            "total_fixed": str(payroll.total_fixed),
            "net_salary": str(payroll.net_salary),
        }

        return JsonResponse({"status": "success", "payroll": data})

    except Employee.DoesNotExist:
        return JsonResponse({"status": "error", "message": "Employee not found"}, status=404)


@login_required
def get_payslip_live_data(request, employee_id):
    if getattr(request.user, 'role', '') != 'admin' and request.user.id != int(employee_id):
        return JsonResponse({"status": "error", "message": "Permission denied"}, status=403)
    try:
        employee = Employee.objects.get(id=employee_id)
        raw_month = request.GET.get('month')
        
        year, month = parse_payroll_month(raw_month)
        pay_period_month = date(year, month, 1)
        today = date.today()

        payroll = get_active_payroll(
            employee=employee,
            pay_period_month=pay_period_month,
            create_if_missing=True,
        )

        current_month = date(today.year, today.month, 1)

        if payroll.is_locked:
            live_values = {
                "early_logout_deductions": to_decimal(payroll.early_logout_deductions or 0),
                "attendance_deductions": to_decimal(payroll.leave_deductions or 0),
                "total_deductions": to_decimal(payroll.total_deductions or 0),
                "net_salary": to_decimal(payroll.net_salary or 0),
            }
        elif pay_period_month < current_month:
            snapshot_and_lock_payroll(request, payroll)
            payroll.refresh_from_db()
            live_values = {
                "early_logout_deductions": to_decimal(payroll.early_logout_deductions or 0),
                "attendance_deductions": to_decimal(payroll.leave_deductions or 0),
                "total_deductions": to_decimal(payroll.total_deductions or 0),
                "net_salary": to_decimal(payroll.net_salary or 0),
            }
        else:
            monthly = compute_monthly_deductions(
                request,
                employee,
                pay_period_month.year,
                pay_period_month.month,
            )
            live_values = calculate_payroll_totals(payroll, monthly)

        attendance = attendance_summary(
            request,
            employee,
            pay_period_month.year,
            pay_period_month.month,
            getattr(settings, "WEEK_OFF_DAYS", 2)
        )

        return JsonResponse({
            "early_logout_deductions": live_values["early_logout_deductions"],
            "attendance_deductions": live_values["attendance_deductions"],
            "leave_deductions": live_values["attendance_deductions"],
            "total_deductions": live_values["total_deductions"],
            "net_salary": live_values["net_salary"],
            "attendance": attendance,
        })

    except Employee.DoesNotExist:
        return JsonResponse({"status": "error", "message": "Employee not found"}, status=404)
    except Exception as exc:
        return JsonResponse({"status": "error", "message": str(exc)}, status=500)

@login_required
@admin_required
@require_POST
def update_payroll_section(request, employee_id):

    today = date.today()
    first_day_of_month = date(today.year, today.month, 1)
    employee = Employee.objects.get(id=employee_id)

    payroll = get_active_payroll(
        employee=employee,
        pay_period_month=first_day_of_month,
        create_if_missing=True,
    )

    if request.method == 'POST':
        if payroll.is_locked:
            return JsonResponse({
                "status": "error",
                "message": "Payroll is locked (salary credited)"
            }, status=400)
        try:
            validate_required_payroll_fields(request.POST)

            payroll.company_name = request.POST["company_name"]
            payroll.office_address = request.POST["office_address"]
            payroll.earning_salary = to_decimal(request.POST["earning_salary"])
            payroll.basic = to_decimal(request.POST["basic"])
            payroll.hra = to_decimal(request.POST["hra"])
            payroll.conveyance_allowance = to_decimal(request.POST["conveyance_allowance"])
            payroll.medical_allowance = to_decimal(request.POST["medical_allowance"])
            payroll.other_allowance = to_decimal(request.POST["other_allowance"])
            payroll.total_fixed = to_decimal(request.POST["total_fixed"])
            payroll.net_salary = to_decimal(request.POST["net_salary"])
            payroll.bank_name = request.POST.get("bank_name", "")
            payroll.account_number = request.POST.get("account_number", "")
            payroll.ifsc_code = request.POST.get("ifsc_code", "")
            payroll.uan_number = request.POST.get("uan_number", "")
            payroll.esi_number = request.POST.get("esi_number", "")

            # Deductions
            payroll.pf = to_decimal(request.POST["pf"])
            payroll.esi = to_decimal(request.POST["esi"])
            payroll.pt = to_decimal(request.POST["pt"])
            payroll.it = to_decimal(request.POST["it"])
            payroll.other_deductions = to_decimal(request.POST["other_deductions"])
            payroll.total_deductions = to_decimal(request.POST["total_deductions"])
            payroll.early_logout_deductions = to_decimal(request.POST["early_logout_deductions"])
            payroll.leave_deductions = to_decimal(request.POST["leave_deductions"])

            payroll.save()
            return JsonResponse({'status': 'success', 'message': 'Payroll updated successfully.'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})

    return JsonResponse({'status': 'error', 'message': 'Invalid request method.'})



def employee_details(request, employee_id):


    employee = get_object_or_404(Employee, id=employee_id)
    data = {
        "id": employee.employee_code,
        "name": employee.full_name,
        "email": employee.email,
        "department": employee.department,
    }
    return JsonResponse(data)

@login_required
@admin_required
@require_POST
def payroll_inline_update_view(request, payroll_id):

    # row-by-row update from inline table editing
    if request.method == "POST":
        payroll = get_object_or_404(PayrollEditable, id=payroll_id)

        # HARDENING CHECKS (VERY IMPORTANT)
        if not payroll.is_active:
            return JsonResponse({
                "status": "error",
                "message": "Cannot edit inactive payroll"
            }, status=400)

        if payroll.is_locked:
            return JsonResponse({
                "status": "error",
                "message": "Payroll is locked"
            }, status=400)

        try:
            payload = json.loads(request.body or "{}")

            payroll.basic = payload.get("basic", payroll.basic)
            payroll.hra = payload.get("hra", payroll.hra)
            payroll.pf = payload.get("pf", payroll.pf)
            payroll.esi = payload.get("esi", payroll.esi)

            payroll.save()

            return JsonResponse({"status": "success"})

        except Exception as e:
            return JsonResponse({
                "status": "error",
                "message": str(e)
            }, status=400)

    return JsonResponse({"status": "error", "message": "Invalid method"}, status=405)



# Salaries
@login_required
def employee_salary_status(request):
    query = (request.GET.get('q') or '').strip()
    raw_month_filter = request.GET.get('month', '').strip()

    if not raw_month_filter:
        raw_month_filter = datetime.now().strftime("%Y-%m")

    try:
        month_label = datetime.strptime(raw_month_filter, "%Y-%m").strftime("%B %Y")
    except ValueError:
        raw_month_filter = ''
        month_label = ''

    role = getattr(request.user, "role", None)

    if role == "admin":
        employees = Employee.objects.exclude(role__in=['manager', 'admin'])
    else:
        employees = Employee.objects.filter(id=request.user.id)

    # -------------------------
    # SEARCH
    # -------------------------
    if query:
        employees = employees.annotate(
            emp_code_str=Cast('employee_code', CharField()),
            emp_id_str=Cast('id', CharField()),
        )

        if query.isdigit():
            employees = employees.filter(
                Q(emp_code_str=query) | Q(emp_id_str=query)
            )
        else:
            employees = employees.filter(
                Q(first_name__icontains=query) |
                Q(last_name__icontains=query) |
                Q(department__icontains=query) |
                Q(designation__icontains=query)
            )

    # -------------------------
    # MONTH RANGE
    # -------------------------
    if raw_month_filter:
        selected_month_start = datetime.strptime(raw_month_filter, "%Y-%m")
        next_month = selected_month_start.replace(day=28) + timedelta(days=4)
        selected_month_end = next_month - timedelta(days=next_month.day)
    else:
        selected_month_start = datetime.now().replace(day=1)
        next_month = selected_month_start.replace(day=28) + timedelta(days=4)
        selected_month_end = next_month - timedelta(days=next_month.day)

    employees = employees.filter(join_date__lte=selected_month_end)

    # -------------------------
    #  BULK CREATE 
    # -------------------------
    emp_ids = list(employees.values_list('id', flat=True))

    existing = set(
        Salary.objects.filter(employee_id__in=emp_ids, month=month_label)
        .values_list('employee_id', flat=True)
    )

    missing = [
        Salary(employee_id=eid, month=month_label, salary_status="PENDING")
        for eid in emp_ids if eid not in existing
    ]

    if missing:
        Salary.objects.bulk_create(missing, ignore_conflicts=True)

    # -------------------------
    # PREFETCH
    # -------------------------
    employees = employees.prefetch_related(
        Prefetch(
            'salary_set',
            queryset=Salary.objects.filter(month=month_label),
            to_attr='salaries'
        )
    )

    # -------------------------
    # PAGINATION
    # -------------------------
    paginator = Paginator(employees, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # -------------------------
    # CONTEXT
    # -------------------------
    context = {
        'employees': page_obj,
        'query': query,
        'month_label': month_label,
        'raw_month_filter': raw_month_filter,
    }

    return render(request, 'emp_sal.html', context)


@login_required
@admin_required
def download_salary_csv(request):
    query = (request.GET.get('q') or '').strip()
    month_raw = (request.GET.get('month') or '').strip()  
    month_label = ''
    if month_raw:
        try:
            month_label = datetime.strptime(month_raw, "%Y-%m").strftime("%B %Y")
        except ValueError:
            month_raw = ''
            month_label = ''


    salaries = Salary.objects.select_related("employee").exclude(employee__role__in=['admin', 'manager'])

    if query:
        salaries = salaries.filter(
            Q(employee__employee_code__icontains=query) |
            Q(employee__first_name__icontains=query) |
            Q(employee__last_name__icontains=query) |
            Q(employee__department__icontains=query) |
            Q(employee__designation__icontains=query)
        )


    if month_label:
        salaries = salaries.filter(month=month_label)


    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="salary_data.csv"'
    writer = csv.writer(response)
    writer.writerow(['EMP ID', 'EMP NAME', 'DEPARTMENT', 'MONTH', 'SALARY STATUS'])

    for sal in salaries:
        writer.writerow([
            sal.employee.employee_code,
            f"{sal.employee.first_name} {sal.employee.last_name}",
            sal.employee.department,
            sal.month,
            sal.get_salary_status_display(),
        ])
    return response


#update salary status
@login_required
@require_POST
def update_salary(request, pk):
    # Restrict to admin role only
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or reverse("salary_status")

    if getattr(request.user, "role", None) != "admin":

        messages.error(request, "You are not authorized to update salary status.")
        return redirect(next_url)

    salary = get_object_or_404(Salary, pk=pk)
    new_status = request.POST.get("salary_status")
    valid_choices = {k for k, _ in Salary.salary_choices}

    if new_status in valid_choices:
        try:
            with transaction.atomic():
                if new_status == "CREDITED":
                    year, month = parse_payroll_month(salary.month)
                    month_date = date(year, month, 1)
                    payroll = get_active_payroll(
                        employee=salary.employee,
                        pay_period_month=month_date,
                        create_if_missing=True,
                    )
                    snapshot_and_lock_payroll(request, payroll)

                salary.salary_status = new_status
                salary.save(update_fields=["salary_status"])
        except (PayrollEditable.MultipleObjectsReturned, ValueError) as exc:
            messages.error(request, str(exc))
            return redirect(next_url)
        except Exception as e:
            logger.exception("Lock error during salary status update")
            messages.error(request, "Unable to update salary status.")
            return redirect(next_url)

        messages.success(request, "Salary status updated successfully.")

    else:
        messages.error(request, "Invalid status.")

    return redirect(next_url)



def get_present_days_from_etimeoffice(request, employee_code, year, month):
    try:
        bundle = get_payroll_attendance_bundle(request, employee_code, year, month)
        return bundle["present_count"]
    except Exception as e:
        logger.error(f"Error fetching present days from etimeoffice: {e}")
        return 0

# -------------------------------
# OPTIMIZED attendance_summary
# -------------------------------
def attendance_summary(request, employee, year, month, week_off_days, preloaded_leaves=None, present_days_cache=None, preloaded_punch_data=None):
    start_time = timezone.now()
    
    calendar_data = calculate_month_working_days(
        year=year,
        month=month,
        week_off_days=week_off_days
    )

    total_working = calendar_data["working_days"]

    start_date = date(year, month, 1)
    end_date = date(year, month, calendar.monthrange(year, month)[1])

    approved_leaves = 0

    try:
        leave_qs = preloaded_leaves if preloaded_leaves is not None else []
        for lv in leave_qs:
            overlap_start = max(lv.start_date, start_date)
            overlap_end = min(lv.end_date, end_date)
            approved_leaves += (overlap_end - overlap_start).days + 1
    except Exception as e:
        logger.error(f"Error calculating approved leaves for employee {employee.id}: {e}")
        approved_leaves = 0

    leaves = approved_leaves
    employee_code = getattr(employee, 'employee_code', None) or str(employee.id)

    # REUSE: Use preloaded punch data OR bundle cache
    if preloaded_punch_data is not None:
        present_count = 0
        for record in preloaded_punch_data:
            in_time = record.get("INTime", "")
            if in_time and in_time.strip() != '--:--':
                present_count += 1
        present_days = present_count
    else:
        # Check bundle (Single pass reuse)
        bundle = get_payroll_attendance_bundle(request, employee_code, year, month)
        present_days = bundle["present_count"]

    lap_days = 0
    duration = (timezone.now() - start_time).total_seconds()
    if duration > 1.0:
        logger.warning(f"Slow attendance_summary: {duration}s for employee {employee_code}")

    return {
        "total_working": total_working,
        "present_days": present_days,
        "leaves": leaves,
        "lap_days": lap_days,
    }
# OPTIMIZED payroll_emp_list_view
# -------------------------------
@login_required
def payroll_emp_list_view(request):

    raw_month_filter = request.GET.get('month', '').strip()
    if raw_month_filter:
        request.session['last_month_filter'] = raw_month_filter
    else:
        raw_month_filter = request.session.get('last_month_filter', '')

    year, month = parse_payroll_month(raw_month_filter)
    selected_date = date(year, month, 1)
    month_label = selected_date.strftime("%B %Y")

    # Ensure raw_month_filter is set for context if it was empty
    if not raw_month_filter:
        raw_month_filter = f"{year}-{month:02d}"

    # Resolve the logged-in employee. This view is always scoped to the
    # current user — request.user IS the employee here.
    employee = request.user

    # -------------------------------
    # Joining date restriction
    # -------------------------------
    join_date = getattr(employee, "join_date", None)
    if join_date and selected_date < join_date.replace(day=1):
        context = {
            "employees": [],
            "month_filter": raw_month_filter,
            "raw_month_filter": raw_month_filter,
            "month_label": month_label,
            "no_record_message": "No payslip record found (before your joining date)."
        }
        return render(request, "payroll_emp.html", context)

    selected_period = date(year, month, 1)

    # -------------------------------
    # Subquery optimization (kept same)
    # -------------------------------
    subquery = PayrollEditable.objects.filter(
        employee=OuterRef("pk"),
        pay_period_month=selected_date,
        is_active=True
    ).order_by("-version", "-id")

    employees = Employee.objects.filter(id=request.user.id).annotate(
        latest_payroll_id=Subquery(subquery.values("id")[:1])
    )

    # -------------------------------
    # ✅ PRELOAD LEAVES (BIG FIX)
    # -------------------------------
    start_date = date(year, month, 1)
    end_date = date(year, month, calendar.monthrange(year, month)[1])

    # ✅ Force evaluation ONCE (important)
    employees = list(employees)

    employee_ids = [emp.id for emp in employees]

    leave_qs = (
        Leave.objects
        .filter(
            employee_id__in=employee_ids,
            status="approved",
            start_date__lte=end_date,
            end_date__gte=start_date
        )
        .only("employee_id", "start_date", "end_date")
    )

    leaves_map = defaultdict(list)

    for lv in leave_qs:
        leaves_map[lv.employee_id].append(lv)

    # -------------------------------
    # Attendance calculation
    # -------------------------------
    week_off_days = getattr(settings, "WEEK_OFF_DAYS", 2)
    present_days_cache = {}

    for emp in employees:
        emp.attendance = attendance_summary(
            request,
            emp,
            year,
            month,
            week_off_days,
            preloaded_leaves=leaves_map.get(emp.id, []),
            present_days_cache=present_days_cache
        )

    # -------------------------------
    # Final response
    # -------------------------------
    context = {
        "employees": employees,
        "month_filter": raw_month_filter,
        "raw_month_filter": raw_month_filter,
        "month_label": month_label,
    }

    return render(request, "payroll_emp.html", context)
 




@login_required
def download_payslip_pdf(request, payroll_id):
    # Ownership isolation
    if getattr(request.user, 'role', '') == "admin":
        payroll = get_object_or_404(
            PayrollEditable,
            id=payroll_id,
            is_active=True
        )
    else:
        payroll = get_object_or_404(
            PayrollEditable,
            id=payroll_id,
            is_active=True,
            employee=request.user
        )
    employee = payroll.employee

    response = HttpResponse(content_type='application/pdf')
    filename = f"Payslip_{employee.first_name}_{payroll.pay_period_month.strftime('%b_%Y')}.pdf"
    response['Content-Disposition'] = f'attachment; filename=\"{filename}\"'

    pdf = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    # -------------------------------
    # Currency Formatter
    # -------------------------------
    def format_currency(value):
        try:
            return f" {float(value):,.2f}"
        except:
            return " 0.00"

    # -------------------------------
    # Background Image (SAFE PATH)
    # -------------------------------
    bg_path = os.path.join(settings.BASE_DIR, "payroll/static/img/letterheadbg.png")
    if os.path.exists(bg_path):
        pdf.drawImage(ImageReader(bg_path), 0, 0, width=width, height=height)

    # -------------------------------
    # Logo (SAFE PATH)
    # -------------------------------
    logo_path = os.path.join(settings.BASE_DIR, "static/img/nsslogo_transparent.png")
    if os.path.exists(logo_path):
        pdf.drawImage(
            ImageReader(logo_path),
            15 * mm,
            height - 45 * mm,
            width=30 * mm,
            preserveAspectRatio=True,
            mask='auto'
        )

    # ---- ---------------------------
    # PAYSLIP HEADER BOX
    # -------------------------------
    header_y = height - 70 * mm
    header_height = 16 * mm

    # Blue rectangle
    pdf.setFillColor(colors.HexColor("#4F81BD"))   # similar blue color
    pdf.rect(
        15 * mm,
        header_y,
        180 * mm,
        header_height,
        fill=True,
        stroke=False
    )

    # PAYSLIP text inside blue box
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 20)

    header_text = "PAYSLIP"
    header_text_width = stringWidth(header_text, "Helvetica-Bold", 20)

    pdf.drawString(
        (width - header_text_width) / 2,
        header_y + 5 * mm,
        header_text
    )

    # -------------------------------
    # Subtitle below header
    # -------------------------------
    content_top = header_y - 10 * mm

    pdf.setFillColor(colors.HexColor("#0C2D48"))
    pdf.setFont("Helvetica-Bold", 13)

    text = "PAYSLIP FOR THE MONTH OF " + payroll.pay_period_month.strftime("%B %Y").upper()
    text_width = stringWidth(text, "Helvetica-Bold", 13)

    pdf.drawString(
        (width - text_width) / 2,
        content_top,
        text
    )

    content_y = content_top - 5 * mm

    # -------------------------------
    # Employee Info
    # -------------------------------
    emp_data = [
        ["Employee ID", employee.employee_code, "Employee Name", f"{employee.first_name} {employee.last_name}"],
        ["Department", employee.department, "Designation", employee.designation_name],
        ["Bank Name", employee.bank_name, "Account Number", employee.account_number],
        ["IFSC Code", employee.ifsc_code, "Date of Joining", employee.join_date.strftime("%d-%m-%Y")],
    ]

    emp_table = Table(
        emp_data, 
        colWidths=[35*mm, 55*mm, 35*mm, 50*mm],
        rowHeights=[9*mm] * len(emp_data))
    emp_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#F2F3F7")),
        ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 11),
        ('FONT', (0, 1), (-1, -1), 'Helvetica', 10),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor("#1B3A6F")),
      
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#0C2D48")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.grey),
    ]))

    content_y -= 40 * mm
    emp_table.wrapOn(pdf, 20 * mm, content_y)
    emp_table.drawOn(pdf, 20 * mm, content_y)
    emp_table_height = len(emp_data) * 5 * mm
    content_y = content_y - emp_table_height - 9 * mm

    # -------------------------------
    # Salary Table 
    # -------------------------------
    salary_data = [
        ["EARNINGS", "AMOUNT", "DEDUCTIONS", "AMOUNT"],
        ["Basic", format_currency(payroll.basic), "PF", format_currency(payroll.pf)],
        ["HRA", format_currency(payroll.hra), "ESI", format_currency(payroll.esi)],
        ["Conveyance", format_currency(payroll.conveyance_allowance), "P.T", format_currency(payroll.pt)],
        ["Medical Allowance", format_currency(payroll.medical_allowance), "Income Tax", format_currency(payroll.it)],
        ["Other Allowance", format_currency(payroll.other_allowance), "Other Deductions", format_currency(payroll.other_deductions)],
        ["", "", "Early Logout Cuttings", format_currency(payroll.early_logout_deductions)],
        ["", "", "Leave Deductions", format_currency(payroll.leave_deductions)],
        ["TOTAL EARNINGS", format_currency(payroll.total_earnings), "TOTAL DEDUCTIONS", format_currency(payroll.total_deductions)],
    ]

    sal_table = Table(
        salary_data, 
        colWidths=[35*mm, 35*mm, 55*mm, 50*mm],
     
        rowHeights=[9*mm] * len(salary_data)   # 👈 same spacing as above table
    )
    sal_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0C2D48")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 12),

        ('BACKGROUND', (0, 8), (1, 8), colors.HexColor("#E9FFE8")),
        ('BACKGROUND', (2, 8), (3, 8), colors.HexColor("#FFE6E6")),
        ('FONT', (0, 8), (-1, 8), 'Helvetica-Bold'),

        ('FONT', (0, 1), (-1, -1), 'Helvetica', 10),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#0C2D48")),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.grey),
    ]))

    content_y -= 60 * mm
    sal_table.wrapOn(pdf, 20 * mm, content_y)
    sal_table.drawOn(pdf, 20 * mm, content_y)

    # -------------------------------
    # NET SALARY 
    # -------------------------------
    content_y -= 20 * mm
    pdf.setFillColor(colors.HexColor("#0C2D48"))
    pdf.rect(20 * mm, content_y, 170 * mm, 12 * mm, fill=True, stroke=False)

    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawString(
        27 * mm,
        content_y + 3 * mm,
        f"NET SALARY : {format_currency(payroll.net_salary)} /-"
    )

    # -------------------------------
    # Footer
    # -------------------------------

    content_y -= 15 * mm   

    pdf.setFont("Helvetica-Oblique", 9)
    pdf.setFillColor(colors.black)

    pdf.drawString(
        20 * mm,
        content_y,
        "This is a system-generated payslip and does not require a physical signature."
    )

    pdf.showPage()
    pdf.save()

    return response

    
def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
 
 
@login_required
@admin_required
def manual_payslip_form(request):
    from django.shortcuts import render
    return render(request, "manual_payslip.html")
 
 
@login_required
@admin_required
@require_POST
def manual_payslip_pdf(request):
    data = request.POST
    # -------------------------------
    # Earnings
    # -------------------------------
    basic = to_float(data.get("basic"))
    hra = to_float(data.get("hra"))
    conveyance = to_float(data.get("conveyance"))
    medical = to_float(data.get("medical"))
    other_allowance = to_float(data.get("other_allowance"))
 
    total_earnings = (
        basic +
        hra +
        conveyance +
        medical +
        other_allowance
    )
 
    # -------------------------------
    # Deductions
    # -------------------------------
    pf = to_float(data.get("pf"))
    esi = to_float(data.get("esi"))
    pt = to_float(data.get("pt"))
    it = to_float(data.get("it"))
    other_deductions = to_float(data.get("other_deductions"))
 
    total_deductions = (
        pf +
        esi +
        pt +
        it +
        other_deductions
    )
 
    # -------------------------------
    # Net Salary
    # -------------------------------
    net_salary = total_earnings - total_deductions
 
 
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = "attachment; filename=Manual_Payslip.pdf"
 
    pdf = canvas.Canvas(response, pagesize=A4)
    width, height = A4
 
    # Background
    bg_path = "payroll/static/img/letterheadbg.png"
    if os.path.exists(bg_path):
        pdf.drawImage(ImageReader(bg_path), 0, 0, width=width, height=height)
 
    # Logo
    logo_path = "static/img/nsslogo_transparent.png"
    if os.path.exists(logo_path):
        pdf.drawImage(ImageReader(logo_path), 15*mm, height-45*mm, width=30*mm, mask="auto")
    month_value = request.POST.get("month", "").strip()
    if not month_value:
        return HttpResponse("Month missing", status=400)
 
    month = datetime.strptime(month_value, "%Y-%m")
    pdf.setFillColor(colors.HexColor("#1B3A6F"))
 
    title = f"PAYSLIP FOR THE MONTH OF {month.strftime('%B %Y').upper()}"
 
    pdf.setFont("Helvetica-Bold", 12)
    x = (210*mm - stringWidth(title, "Helvetica-Bold", 12)) / 2
    pdf.drawString(x, height-80*mm, title)
 
    # Employee Table
    emp_data = [
        ["Employee ID", data["employee_code"], "Employee Name", data["employee_name"]],
        ["Department", data["department"], "Designation", data["designation"]],
        ["Bank Name", data["bank"], "Account Number", data["account"]],
        ["IFSC Code", data["ifsc"], "Date of Joining", data["doj"]],
    ]
 
    emp_table = Table(emp_data, colWidths=[35*mm, 55*mm, 35*mm, 50*mm])
    emp_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#F2F3F7")),
        ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 11),
        ('FONT', (0, 1), (-1, -1), 'Helvetica', 10),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor("#1B3A6F")),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#0C2D48")),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.grey),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    emp_table.wrapOn(pdf, 20*mm, height-120*mm)
    emp_table.drawOn(pdf, 20*mm, height-120*mm)
 
    # Salary Table
    salary_data = [
        ["EARNINGS", "AMOUNT", "DEDUCTIONS", "AMOUNT"],
        ["Basic", f"{basic:.2f}", "PF", f"{pf:.2f}"],
        ["HRA", f"{hra:.2f}", "ESI", f"{esi:.2f}"],
        ["Conveyance", f"{conveyance:.2f}", "P.T", f"{pt:.2f}"],
        ["Medical Allowance", f"{medical:.2f}", "Income Tax", f"{it:.2f}"],
        ["Other Allowance", f"{other_allowance:.2f}", "Other Deductions", f"{other_deductions:.2f}"],
        ["TOTAL EARNINGS", f"{total_earnings:.2f}", "TOTAL DEDUCTIONS", f"{total_deductions:.2f}"],
    ]
 
 
    sal_table = Table(salary_data, colWidths=[35*mm,35*mm,55*mm,50*mm])
    sal_table.setStyle(TableStyle([
        ("GRID",(0,0),(-1,-1),0.5,colors.grey),
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#0C2D48")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("FONT",(0,0),(-1,0),"Helvetica-Bold"),
    ]))
    sal_table.wrapOn(pdf, 20*mm, height-190*mm)
    sal_table.drawOn(pdf, 20*mm, height-190*mm)
 
    # ===============================
    # NET SALARY BAR
    # ===============================
 
    content_y = height - 215 * mm   # position below salary table
 
    pdf.setFillColor(colors.HexColor("#1B3A6F"))
    pdf.rect(20 * mm, content_y, 170 * mm, 12 * mm, fill=True, stroke=False)
 
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawString(
        27 * mm,
        content_y + 3 * mm,
        f"NET SALARY : {net_salary:,.2f} /-"
    )
 
    pdf.setFont("Helvetica-Oblique", 9)
    pdf.setFillColor(colors.HexColor("#020C1E"))
    pdf.drawString(15* mm, 45 * mm, "This is a system-generated payslip and does not require a physical signature.")
 
 
 
    pdf.showPage()
    pdf.save()
    return response


@login_required
def payroll_cuttings_view(request, employee_id=None):
    employees = Employee.objects.all().order_by("first_name", "last_name", "employee_code")

    if getattr(request.user, 'role', '') != 'admin':
        if employee_id and int(employee_id) != request.user.id:
            return HttpResponse("Permission denied", status=403)
        employee = request.user
    elif employee_id:
        employee = get_object_or_404(Employee, id=employee_id)
    else:
        employee = None

    today = date.today()
    raw_month = request.GET.get("month")
    raw_year = request.GET.get("year")
    
    if raw_month and raw_year:
        try:
            month = int(raw_month)
            year = int(raw_year)
        except ValueError:
            year, month = today.year, today.month
    else:
        # Try combined month string if available, or default
        year, month = parse_payroll_month(request.GET.get("month"))

    if month < 1 or month > 12:
        month = today.month

    last_day = calendar.monthrange(year, month)[1]
    default_from_date = f"{year}-{month:02d}-01"
    default_to_date = f"{year}-{month:02d}-{last_day}"

    search = request.GET.get("search", "").strip()
    from_date = request.GET.get("from_date") or default_from_date
    to_date = request.GET.get("to_date") or default_to_date
    page_number = request.GET.get("page")

    filter_params = request.GET.copy()
    if "page" in filter_params:
        filter_params.pop("page")
    filter_query = filter_params.urlencode()

    empty_page_obj = Paginator([], 10).get_page(1)

    if not employee:
        return render(request, "payroll_cuttings.html", {
            "employee": None,
            "employees": employees,
            "results": [],
            "page_obj": empty_page_obj,
            "total_cut": 0,
            "early_logout_total": 0,
            "absent_days": 0,
            "month": month,
            "year": year,
            "search": search,
            "from_date": from_date,
            "to_date": to_date,
            "daily_salary": 0,
            "filter_query": filter_query,
        })

    pay_period_month = date(year, month, 1)
    payroll = get_active_payroll(employee, pay_period_month)
    if not payroll:
        payroll = PayrollEditable(
            employee=employee,
            pay_period_month=pay_period_month,
            pay_period=f"Pay Slip for {pay_period_month.strftime('%b %Y')}",
            version=1,
            is_active=True,
            is_locked=False,
            **build_payroll_snapshot(employee),
        )

    monthly = compute_monthly_deductions(request, employee, year, month)

    results = monthly.get("records", [])
    total_cut = monthly.get("total_cut", Decimal("0"))
    early_logout_total = monthly.get("early_logout_total", Decimal("0"))
    absent_days = monthly.get("absent_days", 0)
    daily_salary = monthly.get("daily_salary", Decimal("0"))

    if search:
        search_query = search.lower()
        results = [
            r for r in results
            if any(
                search_query in str(value).lower()
                for value in [
                    r.get("employee_name", ""),
                    r.get("employee_code", ""),
                    r.get("date", ""),
                    r.get("in", ""),
                    r.get("out", ""),
                    r.get("final_status", ""),
                    r.get("reason", ""),
                ]
            )
        ]

    paginator = Paginator(results, 10)
    page_obj = paginator.get_page(page_number)

    total_cut = round(total_cut, 2)
    early_logout_total = round(early_logout_total, 2)

    context = {
        "employee": employee,
        "employees": employees,
        "results": page_obj.object_list,
        "page_obj": page_obj,
        "total_cut": total_cut,
        "early_logout_total": early_logout_total,
        "absent_days": absent_days,
        "month": month,
        "year": year,
        "search": search,
        "from_date": from_date,
        "to_date": to_date,
        "daily_salary": round(daily_salary, 2),
        "filter_query": filter_query,
    }

    return render(request, "payroll_cuttings.html", context)
