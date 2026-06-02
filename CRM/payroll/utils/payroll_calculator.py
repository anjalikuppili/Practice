from datetime import datetime, date
from decimal import Decimal
from django.utils import timezone


# -------------------------------
# HELPERS
# -------------------------------

def is_empty(val):
    return val in [None, "", "--:--"]


def time_to_minutes(t):
    try:
        h, m = map(int, t.split(":"))
        return h * 60 + m
    except:
        return 0



def calculate_work_minutes(in_time, out_time, is_today):
    if is_empty(in_time):
        return None

    in_min = time_to_minutes(in_time)

    if not is_empty(out_time):
        return time_to_minutes(out_time) - in_min

    if is_today:
        now = timezone.localtime().time()
        now_min = now.hour * 60 + now.minute
        return now_min - in_min

    return None


def parse_date_safe(date_val):
    if isinstance(date_val, (date, datetime)):
        return date_val.date() if isinstance(date_val, datetime) else date_val

    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(date_val), fmt).date()
        except:
            continue
    raise ValueError(f"Invalid date format: {date_val}")




# -------------------------------
# DAILY CALCULATION
# -------------------------------


def calculate_day(record, employee, daily_salary):

    shift = employee.assigned_shift
    if not shift:
        raise Exception(f"No shift assigned for {employee}")

    status = (record.get("Status") or "").upper()
    in_time = record.get("INTime")
    out_time = record.get("OUTTime")
    date_str = record.get("DateString")

    today = timezone.now().date()
    
    # SAFE REUSE: check if date is already parsed in the bundle
    record_date = record.get("record_date") or parse_date_safe(date_str)
    is_today = record_date == today

    # -------------------------------
    # SHIFT CALCULATION (DYNAMIC)
    # -------------------------------

    shift_start = shift.in_time.hour * 60 + shift.in_time.minute
    shift_end = shift.out_time.hour * 60 + shift.out_time.minute

    shift_total_minutes = shift_end - shift_start
    if shift_total_minutes <= 0:
        shift_total_minutes += 24 * 60  # night shift safe

    per_minute_salary = daily_salary / Decimal(shift_total_minutes)

    grace = min(shift.grace_period_minutes or 0, 120)
    in_min = time_to_minutes(in_time)

    # -------------------------------
    # FUTURE DATE
    # -------------------------------

    if record_date > today:
        return {"status": "NA", "cut": Decimal("0"), "reason": "Future Date"}

    # -------------------------------
    # HOLIDAY
    # -------------------------------

    if status in ["HL", "WO"]:
        return {"status": status, "cut": Decimal("0"), "reason": "Holiday"}

    # -------------------------------
    # ABSENT
    # -------------------------------

    if is_empty(in_time) or (is_empty(out_time) and not is_today):
        return {"status": "A", "cut": daily_salary, "reason": "Absent"}

    work_minutes = calculate_work_minutes(in_time, out_time, is_today)

    if work_minutes is None:
        return {"status": "A", "cut": daily_salary, "reason": "Invalid"}

    # -------------------------------
    # HALF DAY (DYNAMIC)
    # -------------------------------

    if in_min >= (shift_start + grace):
        return {
            "status": "HD",
            "cut": (daily_salary / 2).quantize(Decimal("0.01")),
            "reason": "Late Login"
        }

    if work_minutes < (shift_total_minutes * 0.5):
        return {
            "status": "HD",
            "cut": (daily_salary / 2).quantize(Decimal("0.01")),
            "reason": "Low Worktime"
        }

    # -------------------------------
    # EARLY LOGOUT (FULLY DYNAMIC)
    # -------------------------------

    if work_minutes < shift_total_minutes:
        short = shift_total_minutes - work_minutes

        cut = Decimal(short) * per_minute_salary
        cut = cut.quantize(Decimal("0.01"))

        return {
            "status": "EL",
            "cut": cut,
            "reason": f"Early Logout ({short} min)"
        }

    # -------------------------------
    # FULL DAY
    # -------------------------------

    return {"status": "P", "cut": Decimal("0"), "reason": "Full Day"}


# -------------------------------
# SANDWICH RULE
# -------------------------------

def apply_sandwich_rule(records):
    updated = records[:]

    for i in range(1, len(records) - 1):
        prev_status = records[i - 1].get("final_status")
        curr_status = records[i].get("final_status")
        next_status = records[i + 1].get("final_status")

        if prev_status == "A" and next_status == "A":
            if curr_status in ["WO", "HL"]:
                updated[i]["final_status"] = "A"
                updated[i]["cut"] = "FULL"
                updated[i]["reason"] = "Sandwich Rule"

    return updated


# -------------------------------
# MONTHLY CALCULATION
# -------------------------------

def calculate_monthly(employee, records, daily_salary):

    processed = []
    total_cut = Decimal("0")
    total_early_logout = Decimal("0")

    # STEP 1: attach calc
    for r in records:
        calc = r.get("calc", {})

        processed.append({
            **r,
            "final_status": calc.get("status", "A"),
            "cut": calc.get("cut", Decimal("0")),
            "reason": calc.get("reason", "")
        })

    # STEP 2: sandwich
    processed = apply_sandwich_rule(processed)

    # STEP 3: count absents
    absent_days = sum(1 for r in processed if r["final_status"] == "A")

    # STEP 4: apply deductions
    absent_applied = 0

    for r in processed:
        status = r["final_status"]

        if status == "A":
            if absent_applied < 1:
                r["cut_amount"] = Decimal("0")
                r["reason"] = "Paid Leave"
                absent_applied += 1
            else:
                r["cut_amount"] = daily_salary
                total_cut += daily_salary

        elif status == "HD":
            cut = (daily_salary / 2).quantize(Decimal("0.01"))
            r["cut_amount"] = cut
            total_cut += cut

        elif status == "EL":
            cut = Decimal(str(r.get("cut", 0))).quantize(Decimal("0.01"))
            r["cut_amount"] = cut
            total_cut += cut
            total_early_logout += cut

        else:
            r["cut_amount"] = Decimal("0")

    return {
        "records": processed,
        "total_cut": total_cut.quantize(Decimal("0.01")),
        "early_logout_total": total_early_logout.quantize(Decimal("0.01")),
        "absent_days": absent_days,
    }








