from datetime import datetime, timedelta
from collections import defaultdict
from django.utils import timezone
from django.core.cache import cache
from etimeoffice.context_processors import inout_punch_context
from add_employee.models import Employee

from .selectors import (
    get_dashboard_employees,
    get_all_employees_minimal,
    get_employee_map,
    get_pending_leaves,
    get_task_stats,
    get_counts,
    get_lead_summary,
)

# =========================
# FIXED GRAPH FUNCTION
# =========================
def get_attendance_graph_data(InOutPunchData, range_days, employee_codes):
    today = timezone.now().date()

    shift_time = datetime.strptime("09:30", "%H:%M").time()

    #  USE PASSED employee_codes (NO DB HIT)
    all_employee_codes = [str(code).strip() for code in employee_codes]

    #  STEP 2: Build punch map
    punch_map = defaultdict(lambda: defaultdict(list))

    for rec in InOutPunchData:
        try:
            emp_code = str(rec.get("Empcode", "")).strip()
            if not emp_code:
                continue

            dt = datetime.strptime(rec["DateString"], "%d/%m/%Y").date()
            intime = (rec.get("INTime") or "").strip()
            status = (rec.get("Status") or "").strip().upper()

            parsed_time = None
            if intime not in ["", "--:--", "N/A", "00:00"]:
                try:
                    parsed_time = datetime.strptime(intime[:5], "%H:%M").time()
                except:
                    pass

            punch_map[dt][emp_code].append({
                "status": status,
                "time": parsed_time,
            })

        except:
            continue

    #  STEP 3: Build graph
    labels = []
    ontime_data = []
    late_data = []
    absent_data = []
    weekoff_data = []
    holiday_data = []

    for i in range(range_days - 1, -1, -1):

        day = today - timedelta(days=i)
        labels.append(day.strftime("%d %b"))

        records = punch_map.get(day, {})

        on_time = 0
        late = 0
        weekoff = 0
        holiday = 0

        total_employees = len(all_employee_codes)
        holiday_count = 0
        weekoff_count = 0

        for emp_code in all_employee_codes:
            entries = records.get(emp_code)
            if not entries:
                continue

            statuses = {entry["status"] for entry in entries if entry.get("status")}
            if "HL" in statuses:
                holiday_count += 1
            if "WO" in statuses:
                weekoff_count += 1

        if total_employees and holiday_count * 100 >= 80 * total_employees:
            holiday = total_employees
        elif total_employees and weekoff_count * 100 >= 80 * total_employees:
            weekoff = total_employees
        else:
            for emp_code in all_employee_codes:
                entries = records.get(emp_code)

                # --- NO RECORD → ABSENT ---
                if not entries:
                    continue  # will be counted in absent later

                statuses = {entry["status"] for entry in entries if entry.get("status")}

                # --- WEEK OFF ---
                if "WO" in statuses:
                    weekoff += 1
                    continue

                # --- HOLIDAY ---
                if "HL" in statuses:
                    holiday += 1
                    continue

                valid_times = [entry["time"] for entry in entries if entry.get("time")]

                # --- NO VALID TIME → ABSENT ---
                if not valid_times:
                    continue

                earliest = min(valid_times)

                # --- PRESENT / LATE ---
                if earliest <= shift_time:
                    on_time += 1
                else:
                    late += 1

        absent = total_employees - (on_time + late + weekoff + holiday)

        ontime_data.append(on_time)
        late_data.append(late)
        absent_data.append(absent)
        weekoff_data.append(weekoff)
        holiday_data.append(holiday)

    return {
        "attendance_labels": labels,
        "present_data": ontime_data,
        "late_data": late_data,
        "absent_data": absent_data,
        "weekoff_data": weekoff_data,
        "holiday_data": holiday_data,
    }

# =========================
# CORE DASHBOARD SERVICE
# =========================
from datetime import date
from django.utils import timezone
from django.core.cache import cache
from add_employee.models import Employee


def get_dashboard_core_data(request):

    today = timezone.now().date()

    # -------------------------
    # DB DATA (FIXED)
    # -------------------------
    employees_qs = Employee.objects.exclude(employee_code__isnull=True).only(
        "id",
        "employee_code",
        "first_name",
        "last_name",
        "date_of_birth",     
        "image",             
        "profile_image"      
    )

    employees = list(employees_qs)
    count = len(employees)

    # Build employee map
    employee_map = {
        str(emp.employee_code).strip(): f"{emp.first_name} {emp.last_name}".strip()
        for emp in employees
    }

    leaves = get_pending_leaves()
    task_stats = get_task_stats()
    counts = get_counts()
    lead_summary = get_lead_summary()

    # -------------------------
    # API CACHE
    # -------------------------
    range_days = int(request.GET.get("range", 7))
    context_data = None
    api_context_kwargs = {}

    if not request.GET.get("range"):
        api_context_kwargs = {
            "from_date": today - timedelta(days=range_days),
            "to_date": today,
        }

    cache_key = f"dashboard_api_data_{range_days}"
    lock_key = f"dashboard_api_lock_{range_days}"

    InOutPunchData = cache.get(cache_key)

    if InOutPunchData is None:

        lock_acquired = cache.add(lock_key, True, timeout=60)

        if lock_acquired:
            try:
                context_data = inout_punch_context(request, **api_context_kwargs)
                InOutPunchData = context_data.get("InOutPunchData", [])
                cache.set(cache_key, InOutPunchData, timeout=900)
            finally:
                cache.delete(lock_key)
        else:
            InOutPunchData = cache.get(cache_key)

            if InOutPunchData is None:
                context_data = inout_punch_context(request, **api_context_kwargs)
                InOutPunchData = context_data.get("InOutPunchData", [])

    # =========================
    # COMPUTED CACHE
    # =========================
    dashboard_cache_key = f"dashboard_computed_{range_days}_{count}_{today}"

    dashboard_data = cache.get(dashboard_cache_key)

    if not dashboard_data:
        if context_data is None:
            context_data = inout_punch_context(request, **api_context_kwargs)

        most_late = context_data.get("most_late", [])
        most_absent = context_data.get("most_absent", [])

        employee_codes = [
            str(emp.employee_code).strip()
            for emp in employees
        ]

        graph_data = get_attendance_graph_data(
            InOutPunchData,
            range_days,
            employee_codes
        )

        dashboard_data = {
            "attendance_graph": graph_data,
            "present_count": graph_data["present_data"][-1] if graph_data["present_data"] else 0,
            "late_count": graph_data["late_data"][-1] if graph_data["late_data"] else 0,
            "absent_count": graph_data["absent_data"][-1] if graph_data["absent_data"] else 0,
            "most_late": most_late,
            "most_absent": most_absent,
        }

        cache.set(dashboard_cache_key, dashboard_data, timeout=300)

    # =========================
    # 🎂 UPCOMING BIRTHDAYS (FIXED)
    # =========================
    upcoming_birthdays = []
    today = date.today()

    for emp in employees:   

        if not emp.date_of_birth:
            continue

        dob = emp.date_of_birth

        try:
            this_year_bday = dob.replace(year=today.year)
        except ValueError:
            # handle Feb 29 edge case
            this_year_bday = dob.replace(year=today.year, day=28)

        # If already passed → next year
        if this_year_bday < today:
            try:
                this_year_bday = dob.replace(year=today.year + 1)
            except ValueError:
                this_year_bday = dob.replace(year=today.year + 1, day=28)

        days_left = (this_year_bday - today).days

        upcoming_birthdays.append({
            "name": f"{emp.first_name} {emp.last_name}".strip(),
            "image": emp.image,
            "profile_image": emp.profile_image,
            "birthday": this_year_bday,
            "days_left": days_left
        })

    # nearest 3 birthdays
    upcoming_birthdays = sorted(
        upcoming_birthdays,
        key=lambda x: x["days_left"]
    )[:3]

    # =========================
    # FINAL RESPONSE
    # =========================
    return {
        "employees": employees,
        "count": count,
        "leaves": leaves,
        "lead_summary": lead_summary,
        "total_tasks": task_stats["total"] or 0,
        "pending": task_stats["pending"] or 0,
        "completed": task_stats["completed"] or 0,
        "task_chart_data": {
            "total": task_stats["total"] or 0,
            "pending": task_stats["pending"] or 0,
            "completed": task_stats["completed"] or 0,
        },
        "total_leads": counts["total_leads"],
        "total_tickets": counts["total_tickets"],
        "present_count": dashboard_data.get("present_count", 0),
        "absent_count": dashboard_data.get("absent_count", 0),
        "late_count": dashboard_data.get("late_count", 0),
        "most_late": dashboard_data.get("most_late", []),
        "most_absent": dashboard_data.get("most_absent", []),
        "selected_range": range_days,
        "upcoming_birthdays": upcoming_birthdays,   
        **dashboard_data.get("attendance_graph", {}),
    }
#the above is only relared to admin dashboard 

#employee dashboard 


from datetime import timedelta
from django.utils import timezone


def build_attendance_map(InOutPunchData, emp_code):
    emp_code = str(emp_code).strip()
    attendance_map = {}

    for rec in InOutPunchData:
        if str(rec.get("Empcode")).strip() != emp_code:
            continue

        date_str = rec.get("DateString")
        if not date_str:
            continue

        attendance_map[date_str] = rec
        attendance_map[date_str.replace("-", "/")] = rec

    return attendance_map


def is_valid_time(value):
    value = (value or "").strip()
    return value not in {"", "--:--", "00:00"}


def generate_attendance_data(user, attendance_map, start_date, end_date, today, holiday_dates, parse_api_datetime):
    attendance_data = []
    current_date = start_date
    delta = timedelta(days=1)

    while current_date <= end_date:
        final_status = ""
        work_time = None

        if current_date <= today:
            date1 = current_date.strftime("%d/%m/%Y")
            date2 = current_date.strftime("%d-%m-%Y")
            record = attendance_map.get(date1) or attendance_map.get(date2)

            if record:
                status = (record.get("Status") or "").strip().upper()
                in_time = record.get("INTime")
                work_time = record.get("WorkTime") or None
                valid_in = is_valid_time(in_time)

                if status in ["WO", "HL"] and valid_in:
                    final_status = "PH"
                elif status == "P" and valid_in:
                    final_status = "P"
                elif status == "P/2":
                    final_status = "P/2"
                elif status == "WO":
                    final_status = "WO"
                elif status == "HL":
                    final_status = "HL"
                elif status == "A" or not valid_in:
                    final_status = "A"
                else:
                    final_status = "A"
            else:
                final_status = "A"

        attendance_data.append({
            "date": current_date.strftime("%d %b"),
            "status": final_status,
            "work_time": work_time,
        })

        current_date += delta

    return attendance_data

def build_holiday_date_set(holiday_queryset):
    from datetime import timedelta

    holiday_dates = set()

    for holiday in holiday_queryset:
        current = holiday.start_date
        while current <= holiday.end_date:
            holiday_dates.add(current)
            current += timedelta(days=1)

    return holiday_dates


