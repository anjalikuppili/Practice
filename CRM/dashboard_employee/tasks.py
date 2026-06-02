from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from collections import defaultdict
from datetime import datetime

from etimeoffice.context_processors import inout_punch_context
from add_employee.models import Employee
from .services import get_attendance_graph_data


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=30, retry_kwargs={"max_retries": 3})
def refresh_dashboard_api_data(self):
    """
    Fetch attendance API data, cache it,
    and ALSO compute dashboard data (NEW - non-breaking)
    """


    cache_key = "dashboard_api_data"

    # prevent multiple workers hitting API
    if not cache.add("dashboard_api_lock", True, timeout=60):
        return "Another worker is updating cache"

    try:
        # =========================
        # STEP 1: FETCH API DATA (EXISTING)
        # =========================
        context = inout_punch_context(None)
        data = context.get("InOutPunchData", [])

        cache.set(cache_key, data, timeout=300)

        # =========================
        # STEP 2: COMPUTE DASHBOARD DATA (NEW)
        # =========================
        today = timezone.now().date()
        today_str = today.strftime('%d/%m/%Y')
        shift_time = datetime.strptime("09:30", "%H:%M").time()

        employees = list(
            Employee.objects.exclude(role__in=['admin', 'manager'])
            .only("employee_code", "first_name", "last_name")
        )

        employee_map = {
            str(emp.employee_code).strip(): emp.get_full_name()
            for emp in employees
        }

        punch_map = defaultdict(dict)

        for r in data:
            code = str(r.get("Empcode", "")).strip()
            date = r.get("DateString")

            if not code or not date:
                continue

            intime = (r.get("INTime") or "").strip()

            parsed_time = None
            if intime not in ["", "--:--", "N/A", "00:00"]:
                try:
                    parsed_time = datetime.strptime(intime[:5], "%H:%M").time()
                except:
                    pass

            punch_map[date][code] = parsed_time

        # =========================
        # STEP 3: GENERATE FOR RANGES
        # =========================
        for range_days in [7, 14, 30]:

            attendance_graph = get_attendance_graph_data(data, range_days,employee_codes=set(employee_map.keys()))

            present_count = 0
            late_count = 0
            absent_count = 0

            late_counter = defaultdict(int)
            absent_counter = defaultdict(int)

            today_records = punch_map.get(today_str, {})

            for emp in employees:
                emp_code = str(emp.employee_code).strip()
                punch_time = today_records.get(emp_code)

                if not punch_time:
                    absent_count += 1
                    continue

                present_count += 1

                if punch_time > shift_time:
                    late_count += 1
                    late_counter[emp_code] += 1

            most_late = [
                (employee_map.get(code, code), count)
                for code, count in sorted(late_counter.items(), key=lambda x: x[1], reverse=True)[:5]
            ]

            most_absent = [
                (employee_map.get(code, code), count)
                for code, count in sorted(absent_counter.items(), key=lambda x: x[1], reverse=True)[:5]
            ]

            # SAVE FINAL DASHBOARD DATA
            cache.set(
                f"dashboard_computed_{range_days}",
                {
                    "attendance_graph": attendance_graph,
                    "present_count": present_count,
                    "late_count": late_count,
                    "absent_count": absent_count,
                    "most_late": most_late,
                    "most_absent": most_absent,
                },
                timeout=900
            )

        return f"Cached {len(data)} records + dashboard computed"

    finally:
        cache.delete("dashboard_api_lock")
