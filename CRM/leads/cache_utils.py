from django.core.cache import cache
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver

# IMPORTANT: Import models dynamically or at the signal handler to avoid circular imports if needed.
# Since this module will be imported in views.py, it's safer to import models here directly as long as views.py imports this at the end of its model imports.
from add_employee.models import Employee
from tasks.models import Project

def bump_leads_cache(user_id=None):
    """
    Invalidates leads cache for a specific user AND globally.
    """
    try:
        cache.incr("leads_global_version")
    except ValueError:
        cache.set("leads_global_version", 2)
        
    if user_id:
        key = f"leads_version:{user_id}"
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 2)

def get_leads_version(user):
    if user and getattr(user, 'role', '').lower() == "admin":
        return cache.get("leads_global_version", 1)
    return cache.get(f"leads_version:{user.id}", 1) if user and hasattr(user, "id") else 1

def bump_dashboard_cache(user_id=None):
    """
    Invalidates dashboard cache globally and per-user.
    """
    try:
        cache.incr("dashboard_global_version")
    except ValueError:
        cache.set("dashboard_global_version", 2)
        
    if user_id:
        key = f"dashboard_version:{user_id}"
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 2)

def get_dashboard_version(user):
    if user and getattr(user, 'role', '').lower() == "admin":
        return cache.get("dashboard_global_version", 1)
    return cache.get(f"dashboard_version:{user.id}", 1) if user and hasattr(user, "id") else 1

def clear_invoice_cache(user_id=None):
    """
    Safely invalidates invoice cache without dangerous cache.clear()
    """
    try:
        cache.incr("invoice_global_version")
    except ValueError:
        cache.set("invoice_global_version", 2)
        
    if user_id:
        key = f"invoice_version:{user_id}"
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 2)

def get_invoice_version(user):
    if user and getattr(user, 'role', '').lower() == "admin":
        return cache.get("invoice_global_version", 1)
    return cache.get(f"invoice_version:{user.id}", 1) if user and hasattr(user, "id") else 1


# Safely invalidate global dropdown lists when items are added/edited/deleted anywhere
@receiver([post_save, post_delete], sender=Project)
def invalidate_projects_cache(sender, **kwargs):
    cache.delete("projects_list")

@receiver([post_save, post_delete], sender=Employee)
def invalidate_employees_cache(sender, **kwargs):
    cache.delete("employees_list")
