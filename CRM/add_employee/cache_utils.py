from django.core.cache import cache

# ==============================================================================
# CACHE KEYS
# ==============================================================================
# Cache for employee-related dropdowns (Departments, Designations, Shifts, Managers)
# used in add/edit employee forms to avoid heavy DB hits on every page load.
CACHE_KEY_DROPDOWNS = "employee_dropdowns_v1"

# Cache for total employee count to optimize pagination in the employee list view.
CACHE_KEY_TOTAL_COUNT = "employee_count_v1"


# ==============================================================================
# INVALIDATION HELPERS
# ==============================================================================

def invalidate_employee_dropdowns():
    """
    Clears the cached dropdown data. Call this whenever Departments, 
    Designations, Shifts, or Employee names/existence change.
    """
    cache.delete(CACHE_KEY_DROPDOWNS)

def invalidate_employee_count():
    """
    Clears the cached total employee count. Call this whenever an 
    employee is added or deleted.
    """
    cache.delete(CACHE_KEY_TOTAL_COUNT)

def invalidate_all_employee_caches():
    """
    Convenience helper to clear all employee-related caches.
    Recommended for high-impact changes like employee creation/deletion.
    """
    invalidate_employee_dropdowns()
    invalidate_employee_count()

def invalidate_holiday_related_caches():
    """
    Invalidates caches that depend on holiday data, specifically 
    dashboard attendance widgets.
    """
    # Known ranges used in dashboard_employee/services.py
    for r in [7, 30]:
        cache.delete(f"dashboard_api_data_{r}")
    # Note: dashboard_computed keys depend on 'count' and 'today' (date),
    # so they naturally rotate daily, but we can't easily target them
    # without patterns. They will expire after 5 mins anyway.

