import re
from calendar import monthrange
from datetime import datetime, date, timedelta
from decimal import Decimal
from django.db.models import Q

def is_strong_password(password):
    """
    Validates that a password is strong:
    - At least 1 lowercase, 1 uppercase, 1 digit, 1 special char, min 8 chars.
    - No sequential numbers (123) or letters (abc).
    """
    if not password:
        return False, "Password is required"
        
    pattern = re.compile(
        r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&])[A-Za-z\d@$!%*?&]{8,}$'
    )

    if not pattern.match(password):
        return False, "Password must contain upper, lower, number & special character"

    # Block numeric sequences
    for i in range(len(password) - 2):
        if password[i:i+3].isdigit():
            if int(password[i+1]) == int(password[i]) + 1 and int(password[i+2]) == int(password[i+1]) + 1:
                return False, "Sequential numbers are not allowed"

    # Block alphabet sequences
    lower = password.lower()
    for i in range(len(lower) - 2):
        if ord(lower[i+1]) == ord(lower[i]) + 1 and ord(lower[i+2]) == ord(lower[i+1]) + 1:
            return False, "Sequential letters are not allowed"

    return True, ""

def parse_date_safe(val, date_format="%Y-%m-%d"):
    """Safely parse a date string into a date object."""
    if not val or str(val).strip().lower() in ['none', 'null', '', 'undefined']:
        return None
    try:
        if isinstance(val, datetime):
            return val.date()
        return datetime.strptime(str(val).strip(), date_format).date()
    except (ValueError, TypeError):
        return None

def safe_float(val):
    """Safely convert a value to a Decimal, handling currency symbols and commas."""
    try:
        if val in (None, '', 'null', 'None', 'undefined'):
            return Decimal('0.00')
        clean_val = str(val).replace('₹', '').replace(',', '').strip()
        if not clean_val:
            return Decimal('0.00')
        return Decimal(clean_val)
    except (ValueError, TypeError, AttributeError):
        return Decimal('0.00')

def safe_int(val, default=0):
    """Safely convert a value to an integer."""
    try:
        if val in (None, '', 'null', 'None', 'undefined'):
            return default
        return int(float(val)) # Handle '1.0' case
    except (ValueError, TypeError):
        return default

def safe_str(val):
    """Normalize a string, returning None for empty/null-like values."""
    if val is None:
        return None
    s = str(val).strip()
    if s.lower() in ['none', 'null', '', 'undefined']:
        return None
    return s

def calculate_month_working_days(year, month, week_off_days):
    """
    Calculates total working days in a month.
    Excludes holidays from add_employee.models.Holiday
    Excludes week-off days (passed as list of weekday indices).
    """
    from .models import Holiday

    month_start = date(year, month, 1)
    # Get last day of month
    last_day = monthrange(year, month)[1]
    month_end = date(year, month, last_day)

    # 1. Total days in month
    total_days = last_day

    # 2. Build a set of holiday dates for this month
    holiday_dates = set()
    holidays = Holiday.objects.filter(
        start_date__lte=month_end,
        end_date__gte=month_start
    ).only('start_date', 'end_date')
    for h in holidays:
        curr = max(h.start_date, month_start)
        last = min(h.end_date, month_end)
        while curr <= last:
            holiday_dates.add(curr)
            curr += timedelta(days=1)

    # 3. Handle week_off_days format (list or int)
    if isinstance(week_off_days, int):
        # Fallback if an int was passed instead of a list (e.g., [5, 6] for Sat/Sun)
        # Traditionally 2 might mean 2 days, but usually, a list is expected.
        # We will assume [6] (Sunday) if it's not a list for safety.
        week_off_list = [6]
    else:
        week_off_list = week_off_days

    # 4. Iterate and count working days
    working_days = 0
    curr = month_start
    while curr <= month_end:
        # Not a week-off AND not a holiday
        if curr.weekday() not in week_off_list and curr not in holiday_dates:
            working_days += 1
        curr += timedelta(days=1)

    return {
        "working_days": working_days,
        "total_days": total_days,
        "holiday_count": len(holiday_dates)
    }