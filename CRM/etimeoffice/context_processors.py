import requests
import logging
from datetime import timedelta, datetime
from collections import defaultdict, Counter
from django.utils import timezone
from add_employee.models import Employee
from django.core.cache import cache
from django.conf import settings
import time

logger = logging.getLogger(__name__)

def inout_punch_context(request, emp_code=None, from_date=None, to_date=None):

    if request:
        emp_code = emp_code or request.GET.get("emp_code") or request.POST.get("emp_code") or "ALL"
    else:
        emp_code = emp_code or "ALL"
    
    is_ajax = (
        request and request.path.endswith("get_filtered_attendance")
    )

    today = timezone.now().date()

    if not (from_date and to_date):
        if request:
            fd = request.GET.get("from_date") or request.POST.get("from_date")
            td = request.GET.get("to_date") or request.POST.get("to_date")
        else:
            fd = td = None

        if fd and td:
            try:
                from_date = datetime.strptime(fd, "%Y-%m-%d").date()
                to_date = datetime.strptime(td, "%Y-%m-%d").date()
            except Exception:
                try:
                    from_date = datetime.strptime(fd, "%d/%m/%Y").date()
                    to_date = datetime.strptime(td, "%d/%m/%Y").date()
                except Exception:
                    from_date = None
                    to_date = None

    if not (from_date and to_date):
        range_days = 30
        if request:
            try:
                range_param = request.GET.get("range")
                if range_param:
                    range_days = int(range_param)
            except Exception:
                range_days = 30
        to_date = today
        from_date = today - timedelta(days=range_days)

    def parse_date_safe(ds):
        ds = str(ds).replace("-", "/")
        try:
            return datetime.strptime(ds, "%d/%m/%Y")
        except Exception:
            try:
                return datetime.strptime(ds, "%d/%m/%y")
            except Exception:
                return datetime(1900, 1, 1)

    # -----------------------------
    # TIERED CACHE LOGIC
    # -----------------------------
    raw_cache_key = f"raw_etimeoffice:{emp_code}:{from_date}:{to_date}"
    lock_key = f"lock_etimeoffice:{emp_code}:{from_date}:{to_date}"
    final_cache_key = f"etimeoffice:{emp_code}:{from_date}:{to_date}:{is_ajax}"
    
    cached_context = cache.get(final_cache_key)
    if cached_context:
        return cached_context

    InOutPunchData = cache.get(raw_cache_key)
    
    if InOutPunchData is None:
        # 3. CONCURRENCY LOCK (Stampede Protection)
        lock_acquired = cache.add(lock_key, "locked", timeout=20)
        
        if not lock_acquired:
            # Another worker is fetching. Spin-wait briefly.
            for _ in range(10): 
                time.sleep(0.5)
                InOutPunchData = cache.get(raw_cache_key)
                if InOutPunchData is not None:
                    break
        
        # 4. FETCH DATA (If still missing)
        if InOutPunchData is None:
            try:
                # Build URL and Params
                api_url = "https://api.etimeoffice.com/api/DownloadInOutPunchData"
                
                # AUTH PARITY: Use settings or the original hardcoded defaults
                username = getattr(settings, 'ETIMEOFFICE_USERNAME', "23190619:Nithish:Gkraocp@231906:true")
                password = getattr(settings, 'ETIMEOFFICE_PASSWORD', "")

                params = {
                    "Empcode": emp_code,
                    "FromDate": from_date.strftime("%d/%m/%Y"),
                    "ToDate": to_date.strftime("%d/%m/%Y"),
                }

                response = requests.get(api_url, params=params, auth=(username, password), timeout=15)
                
                if response.status_code == 200:
                    data = response.json()
                    temp_data = data.get("InOutPunchData", [])
                    
                    if temp_data:
                        # NORMALIZATION (Inside Lock)
                        for record in temp_data:
                            if "Empcode" in record:
                                record["Empcode"] = str(record["Empcode"]).strip()
                            if "Name" in record and record["Name"]:
                                record["Name"] = record["Name"].strip().title()
                            if "Status" in record and record["Status"]:
                                record["Status"] = record["Status"].strip().upper()
                            if "DateString" in record:
                                record["DateString"] = record["DateString"].strip()

                            for t in ["INTime", "OUTTime"]:
                                if t in record:
                                    val = str(record[t]).strip()
                                    record[t] = "--:--" if val in ["", "None", "null", "N/A"] else val

                        # SORTING PARITY: Date primary, Empcode secondary
                        temp_data.sort(key=lambda x: (
                            parse_date_safe(x.get("DateString", "01/01/2000")),
                            x.get("Empcode", "")
                        ))
                        
                        InOutPunchData = temp_data
                        # Store in Raw Cache (Shared between AJAX/Non-AJAX)
                        cache.set(raw_cache_key, InOutPunchData, timeout=600)
                else:
                    logger.error(f"ETimeOffice API Error: {response.status_code}")
            except Exception as e:
                logger.error(f"ETimeOffice Fetch Exception: {str(e)}")
            finally:
                if lock_acquired:
                    cache.delete(lock_key)

    if not InOutPunchData:
        return {
            "InOutPunchData": [], "attendance": {}, "attendance_details": {},
            "most_late": [], "most_absent": [], "Empcode": [], "INTime": [],
            "OUTTime": [], "WorkTime": [], "OverTime": [], "BreakTime": [],
            "Status": [], "DateString": [], "Remark": [], "Erl_Out": [],
            "Late_In": [], "Name": []
        }

    # -----------------------------
    # ANALYTICS PROCESSING (Mode Specific)
    # -----------------------------
    if not is_ajax:
        attendance_summary = {
            "total_working": 0, "present_days": 0, "leaves": 0,
            "week_off": 0, "paid_days": 0, "lap_days": 0
        }
        attendance_details = defaultdict(lambda: {"present": [], "late": [], "absent": []})
        late_counter = Counter()
        absent_counter = Counter()

        for record in InOutPunchData:
            name = record.get("Name", "Unknown")
            status = (record.get("Status") or "").strip().upper()
            date_str = record.get("DateString")
            late_in = record.get("Late_In")

            if status in ["P", "P/2", "A", "WO"]:
                attendance_summary["total_working"] += 1

            if status == "P":
                attendance_summary["present_days"] += 1
                if late_in and late_in != "00:00":
                    late_counter[name] += 1
            elif status == "P/2":
                attendance_summary["present_days"] += 0.5
            elif status == "A":
                attendance_summary["leaves"] += 1
                absent_counter[name] += 1
            elif status == "WO":
                attendance_summary["week_off"] += 1

            # STRUCTURED VIEW PARITY (Strict if/elif/else chain)
            if status == "A":
                attendance_details[date_str]["absent"].append(name)
            elif late_in and late_in != "00:00":
                attendance_details[date_str]["late"].append(name)
            else:
                attendance_details[date_str]["present"].append(name)

        attendance_summary["paid_days"] = round(attendance_summary["present_days"], 2)
        attendance_summary["lap_days"] = round(
            attendance_summary["total_working"] - attendance_summary["paid_days"], 2
        )
        most_late = sorted(late_counter.items(), key=lambda x: x[1], reverse=True)[:5]
        most_absent = sorted(absent_counter.items(), key=lambda x: x[1], reverse=True)[:5]
    else:
        attendance_summary, attendance_details, most_late, most_absent = {}, {}, [], []

    context = {
        "InOutPunchData": InOutPunchData,
        "attendance": attendance_summary,
        "attendance_details": dict(attendance_details),
        "most_late": most_late,
        "most_absent": most_absent,
        "Empcode": [r.get("Empcode") for r in InOutPunchData],
        "INTime": [r.get("INTime") for r in InOutPunchData],
        "OUTTime": [r.get("OUTTime") for r in InOutPunchData],
        "WorkTime": [r.get("WorkTime") for r in InOutPunchData],
        "OverTime": [r.get("OverTime") for r in InOutPunchData],
        "BreakTime": [r.get("BreakTime") for r in InOutPunchData],
        "Status": [r.get("Status") for r in InOutPunchData],
        "DateString": [r.get("DateString") for r in InOutPunchData],
        "Remark": [r.get("Remark") for r in InOutPunchData],
        "Erl_Out": [r.get("Erl_Out") for r in InOutPunchData],
        "Late_In": [r.get("Late_In") for r in InOutPunchData],
        "Name": [r.get("Name") for r in InOutPunchData],
    }
    cache.set(final_cache_key, context, timeout=600)
    return context


def payslip_context(request):
    api_data = inout_punch_context(request)

    employees = list(
        Employee.objects.exclude(employee_code__isnull=True)
        .values("id", "employee_code", "first_name", "last_name")
    )

    return {
        "employees": employees,
        "InOutPunchData": api_data.get("InOutPunchData", []),
        "attendance": api_data.get("attendance", {}),
    }
 