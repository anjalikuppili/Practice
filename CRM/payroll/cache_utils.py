# payroll/cache_utils.py
#
# PHASE 3B — CONTROLLED GLOBAL CACHE LAYER
#
# RULES (DO NOT VIOLATE):
#   - Cache ONLY raw attendance punch data, monthly present-day counts,
#     and attendance summaries.
#   - NEVER cache payroll totals, net salary, deductions, or locked state.
#   - NEVER cache failed API responses, empty outage responses, or
#     malformed payloads.
#   - Use SHORT TTL (60–300 seconds) only — attendance changes frequently
#     during working hours.
#   - Invalidation is TTL-driven initially. Full signal-based invalidation
#     is a future phase.
#
# Matches the pattern of leads/cache_utils.py and add_employee/cache_utils.py.

import logging

from django.core.cache import cache

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# TTL CONSTANTS
# ---------------------------------------------------------------------------

# Raw punch records from the external attendance API.
# Short TTL because records change during working hours.
ATTENDANCE_PUNCH_TTL = 120  # 2 minutes

# Monthly present-day count derived from punch records.
# Slightly longer — this is a stable aggregate for past months.
ATTENDANCE_SUMMARY_TTL = 180  # 3 minutes

# ---------------------------------------------------------------------------
# CACHE KEY HELPERS
# ---------------------------------------------------------------------------


def get_attendance_punch_cache_key(employee_code, from_date, to_date):
    """
    Returns a scoped Redis key for raw attendance punch records.

    Args:
        employee_code: The employee's attendance system code (str/int).
        from_date:     datetime.date — start of the range.
        to_date:       datetime.date — end of the range.

    Returns:
        str: e.g. "payroll:punch:EMP001:2025-04-01:2025-04-30"
    """
    return (
        f"payroll:punch:{employee_code}"
        f":{from_date.isoformat()}:{to_date.isoformat()}"
    )


def get_attendance_summary_cache_key(employee_id, year, month):
    """
    Returns a scoped Redis key for a monthly present-day count summary.

    Args:
        employee_id: Employee DB primary key (int).
        year:        int
        month:       int (1–12)

    Returns:
        str: e.g. "payroll:summary:42:2025:4"
    """
    return f"payroll:summary:{employee_id}:{year}:{month}"


# ---------------------------------------------------------------------------
# GETTER / SETTER HELPERS — PUNCH DATA
# ---------------------------------------------------------------------------


def get_cached_punch_data(employee_code, from_date, to_date):
    """
    Fetches raw punch records from Redis cache.

    Returns:
        list | None: Cached records, or None on cache miss.
    """
    key = get_attendance_punch_cache_key(employee_code, from_date, to_date)
    return cache.get(key)


def set_cached_punch_data(employee_code, from_date, to_date, records):
    """
    Stores raw punch records in Redis with a short TTL.

    IMPORTANT: This must NEVER be called with:
      - an empty list resulting from a failed/outage API response
      - malformed or sentinel data (e.g. datetime.min records)

    The caller (fetch_punch_data) is responsible for ensuring only valid,
    non-empty results are cached.

    Args:
        employee_code: str/int
        from_date:     datetime.date
        to_date:       datetime.date
        records:       list of raw punch record dicts
    """
    if not records:
        # Safety guard: never cache empty results — avoids sticky-failure
        # cache poisoning during outages. The next request will re-try.
        logger.debug(
            "Skipping cache set for empty punch records: employee=%s %s→%s",
            employee_code, from_date, to_date,
        )
        return

    key = get_attendance_punch_cache_key(employee_code, from_date, to_date)
    cache.set(key, records, timeout=ATTENDANCE_PUNCH_TTL)
    logger.debug(
        "Cached punch records: employee=%s %s→%s (TTL=%ss, count=%d)",
        employee_code, from_date, to_date, ATTENDANCE_PUNCH_TTL, len(records),
    )


# ---------------------------------------------------------------------------
# GETTER / SETTER HELPERS — PRESENT-DAY SUMMARY
# ---------------------------------------------------------------------------


def get_cached_attendance_summary(employee_id, year, month):
    """
    Fetches a cached monthly present-day count from Redis.

    Returns:
        int | None: Cached present-day count, or None on cache miss.
    """
    key = get_attendance_summary_cache_key(employee_id, year, month)
    return cache.get(key)


def set_cached_attendance_summary(employee_id, year, month, present_days):
    """
    Stores a monthly present-day count in Redis with a moderate TTL.

    Only stores integer present-day counts derived from valid punch data.
    Never call this if the underlying punch fetch returned empty/error data.

    Args:
        employee_id:  int
        year:         int
        month:        int (1–12)
        present_days: int
    """
    key = get_attendance_summary_cache_key(employee_id, year, month)
    cache.set(key, present_days, timeout=ATTENDANCE_SUMMARY_TTL)
    logger.debug(
        "Cached attendance summary: employee_id=%s %s-%02d → present_days=%d (TTL=%ss)",
        employee_id, year, month, present_days, ATTENDANCE_SUMMARY_TTL,
    )


# ---------------------------------------------------------------------------
# INVALIDATION HELPERS
# ---------------------------------------------------------------------------


def invalidate_employee_attendance_cache(employee_code, employee_id, from_date, to_date):
    """
    Explicitly invalidates punch + summary caches for a specific
    employee and date range.

    When to call:
      - After a leave approval or leave update for this employee+month.
      - After an attendance sync/import that updates this employee.
      - After an admin-side attendance correction.

    Note: Initially, SHORT TTL is the primary invalidation mechanism.
    This helper is provided for future use and for targeted invalidation
    during leave approval flows.

    Args:
        employee_code: str/int — used for punch key
        employee_id:   int     — used for summary key
        from_date:     datetime.date
        to_date:       datetime.date
    """
    punch_key = get_attendance_punch_cache_key(employee_code, from_date, to_date)
    cache.delete(punch_key)
    logger.info(
        "Invalidated punch cache: employee_code=%s %s→%s",
        employee_code, from_date, to_date,
    )

    year = from_date.year
    month = from_date.month
    summary_key = get_attendance_summary_cache_key(employee_id, year, month)
    cache.delete(summary_key)
    logger.info(
        "Invalidated attendance summary cache: employee_id=%s %s-%02d",
        employee_id, year, month,
    )
