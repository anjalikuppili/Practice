from calendar import monthrange
from datetime import date, timedelta
 
from .models import Leave
from add_employee.models import Holiday   #  we reuse your Holiday model
from decimal import Decimal
 
 
from django.conf import settings

def is_weekoff(day):
    week_off_days = getattr(settings, "WEEK_OFF_DAYS", [6])
    return day.weekday() in week_off_days

 
def _get_holiday_dates_for_month(year, month):
    """
    Build a set of all holiday dates that fall inside the given month.
    This avoids recalculating it for each leave.
    """
    month_start = date(year, month, 1)
    month_end = date(year, month, monthrange(year, month)[1])
 
    holiday_dates = set()
 
    # Only fetch holidays that overlap this month
    holidays = Holiday.objects.filter(
        start_date__lte=month_end,
        end_date__gte=month_start
    )
 
    for holiday in holidays:
        current = max(holiday.start_date, month_start)
        last = min(holiday.end_date, month_end)
 
        while current <= last:
            holiday_dates.add(current)
            current += timedelta(days=1)
 
    return holiday_dates
 
 
def get_monthly_approved_leaves(employee, year, month):
    """
    Returns count of approved leave DAYS for a given employee in a given month.
    Now supports:
       - Half-day leaves (0.5 day)
       - Excluding holidays & week-offs
    """
 
    month_start = date(year, month, 1)
    month_end = date(year, month, monthrange(year, month)[1])
 
    approved_leaves = Leave.objects.filter(
        employee=employee,
        status="approved",
        start_date__lte=month_end,
        end_date__gte=month_start,
    )
 
    # Precompute holidays for this month
    holiday_dates = _get_holiday_dates_for_month(year, month)
 
    total_days = Decimal("0.0") 
    for leave in approved_leaves:
        # Clamp leave range to current month
        start = max(leave.start_date, month_start)
        end = min(leave.end_date, month_end)
 
        # ------------------------------
        # HALF-DAY LEAVE HANDLING
        # ------------------------------
        # By our design, half-day is always a single day
        if getattr(leave, "leave_mode", "full") == "half":
            # half-day only counts if that day is within this month and not holiday/weekoff
            day = leave.start_date
            if month_start <= day <= month_end:
                if (day not in holiday_dates) and not is_weekoff(day):
                    total_days += Decimal("0.5")
            # continue to next leave (no looping over range)
            continue
 
        # ------------------------------
        # FULL-DAY LEAVE HANDLING
        # ------------------------------
        current = start
        while current <= end:
            if (current not in holiday_dates) and not is_weekoff(current):
                total_days += Decimal("1")
            current += timedelta(days=1)
 
    return total_days
 
from datetime import date, timedelta
from django.db.models import Sum
 
from .models import Leave
 
 
def get_paid_leave_summary(employee, as_of_date=None, monthly_quota=1, yearly_quota=12):
    """
    Returns a dict with:
      - current_month_leaves: total approved leave days this month
      - carry_forward_in: paid leave carried into this month
      - remaining_after: remaining paid leave after this month's usage
      - paid_used_this_month: how many of this month's leaves are paid
    Logic:
      - Every month: +monthly_quota to pool
      - Unused quota carries forward
      - Cancelled leaves do NOT count
    """
    monthly_quota = Decimal(str(monthly_quota)) 
    yearly_quota = Decimal(str(yearly_quota)) 

 
    if as_of_date is None:
        as_of_date = date.today()
 
    year_start = date(as_of_date.year, 1, 1)
 
    # 1) How many months have fully passed BEFORE this month
    months_before = as_of_date.month - 1
    quota_before = months_before * monthly_quota
 
    # Cap by yearly quota
    quota_before = min(quota_before, yearly_quota)
 
    # 2) Leaves used BEFORE this month (approved, not cancelled)
    if months_before > 0:
        prev_month_last_day = date(as_of_date.year, as_of_date.month, 1) - timedelta(days=1)
        used_before = (
            Leave.objects.filter(
                employee=employee,
                status="approved",
                is_cancelled=False,
                start_date__gte=year_start,
                start_date__lte=prev_month_last_day,
            )
            .aggregate(total=Sum("calculated_days"))["total"] or Decimal("0")
        )
    else:
        used_before = Decimal("0") 
    # Carry-forward into this month
    carry_forward_in = max(quota_before - used_before, Decimal("0")) 
    # 3) This month's approved leaves (working days, half-days, etc.)
    current_month_leaves = get_monthly_approved_leaves(
        employee,
        as_of_date.year,
        as_of_date.month,
    )
 
    # 4) Available paid leave this month (carry + this month’s 1 day)
    this_month_quota = monthly_quota
    total_available_this_month = carry_forward_in + this_month_quota
 
    # Don’t exceed yearly quota overall
    # Total available in year so far:
    max_available_so_far = min(
        (months_before + 1) * monthly_quota,
        yearly_quota
    )
    # Adjust available this month so we don't exceed yearly limit:
    remaining_room_this_year = max_available_so_far - used_before
    total_available_this_month = min(total_available_this_month, remaining_room_this_year)
 
    # 5) How much of this month’s leave is paid vs unpaid
    paid_used_this_month = min(current_month_leaves, total_available_this_month)
    remaining_after = max(total_available_this_month - current_month_leaves, Decimal("0")) 
    return {
        "current_month_leaves": Decimal(str(current_month_leaves or 0)),
        "carry_forward_in": Decimal(str(carry_forward_in or 0)),
        "remaining_after": Decimal(str(remaining_after or 0)),
        "paid_used_this_month": Decimal(str(paid_used_this_month or 0)),
        "monthly_quota": Decimal(str(monthly_quota)),
        "yearly_quota": Decimal(str(yearly_quota)),
    }

 




from datetime import date
from django.db.models import Sum
from leaves.models import Leave, LeaveBalance
 
 
def apply_year_end_carry_forward(employee, year):
    """
    Finalized corporate policy:
    - Yearly quota: 12
    - Max carry-forward: 5
    - Reset on Jan 1
    """
 
    YEARLY_QUOTA = 12
    MAX_CARRY_FORWARD = 5
 
    year_start = date(year, 1, 1)
    year_end = date(year, 12, 31)
 
    used_days = (
        Leave.objects.filter(
            employee=employee,
            status="approved",
            is_cancelled=False,
            start_date__gte=year_start,
            start_date__lte=year_end
        )
        .aggregate(total=Sum("calculated_days"))["total"] or Decimal("0")
    )
 
    unused = max(Decimal(str(YEARLY_QUOTA)) - used_days, Decimal("0"))
    carry_forward = min(unused, MAX_CARRY_FORWARD)
 
    # Save safely
    LeaveBalance.objects.update_or_create(
        employee=employee,
        year=year + 1,
        defaults={"carried_forward": carry_forward}
    )
 
    return {
        "employee": employee.id,
        "previous_year": year,
        "used": float(used_days),
        "unused": float(unused),
        "carried_forward": float(carry_forward),
        "policy": "Max 5 days carry-forward, Jan reset"
    }
 
 