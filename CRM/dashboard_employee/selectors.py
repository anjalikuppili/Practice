from django.db.models import Count, Q
from django.contrib.auth import get_user_model
from add_employee.models import Employee
from leaves.models import Leave
from tasks.models import Task
from leads.models import Lead
from support_ticket.models import Ticket
from django.core.cache import cache
from add_employee.models import Holiday
from tasks.models import Project


User = get_user_model()


def get_dashboard_employees():
    return (
        User.objects
        .exclude(role__in=['admin', 'manager'])
        .only("id", "employee_code", "first_name", "last_name")
    )


def get_all_employees_minimal():
    return (
        Employee.objects
        .exclude(role__in=['admin', 'manager'])
        .only("id", "employee_code")
    )


def get_employee_map():
    return {
        str(emp.employee_code).strip(): emp.get_full_name()
        for emp in Employee.objects.exclude(employee_code__isnull=True)
    }


def get_pending_leaves():
    """
    Return only real leave applications submitted by employees.

    Default leave-balance rows created during employee onboarding have
    NULL (or blank) start_date / end_date. Filtering those out prevents
    allocation rows from appearing in the admin dashboard leave queue.
    """
    return (
        Leave.objects
        .select_related("employee")
        .only(
            "id",
            "start_date",
            "end_date",
            "calculated_days",
            "reason",
            "admin_permission",
            "employee__first_name",
            "employee__last_name",
            "employee__mobile_number",
        )
        .filter(
            admin_permission="Pending",
            start_date__isnull=False,
            end_date__isnull=False,
        )
        .order_by("-id")
    )


def get_task_stats():
    stats = Task.objects.aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(employee_review__in=["Not Started", "Inprogress"])),
        completed=Count("id", filter=Q(employee_review="Completed")),
    )

    return {
        "total": stats["total"] or 0,
        "pending": stats["pending"] or 0,
        "completed": stats["completed"] or 0,
    }


def get_counts():
    cache_key = "dashboard_counts"

    data = cache.get(cache_key)

    if data:
        return data

    data = {
        "total_leads": Lead.objects.count(),
        "total_tickets": Ticket.objects.count(),
    }

    cache.set(cache_key, data, timeout=300)

    return data


def get_lead_summary():
    return (
        Employee.objects
        .annotate(lead_count=Count("created_leads"))
        .filter(lead_count__gt=0)
        .only("id", "first_name")
        .order_by("-lead_count")
    )


# ---------------------------------------------------------------------------
# Employee dashboard selectors
# ---------------------------------------------------------------------------

def get_task_counts(user):
    tasks = Task.objects.filter(employee=user)

    return tasks.aggregate(
        total=Count("id"),
        completed=Count("id", filter=Q(manager_review__iexact="Completed"))
    )


def get_project_stats(user):
    tasks = Task.objects.filter(employee=user)

    return (
        tasks
        .values("project__project_name")
        .annotate(
            total_proj=Count("id"),
            not_started=Count("id", filter=Q(employee_review__iexact="Not Started")),
            in_progress=Count("id", filter=Q(employee_review__iexact="Inprogress")),
            completed=Count("id", filter=Q(employee_review__iexact="Completed")),
        )
    )


def get_leave_data(user):
    leaves = Leave.objects.filter(employee=user)
    approved = leaves.filter(status="approved").count()
    return leaves, approved


def get_upcoming_holidays(today):
    return Holiday.objects.filter(
        start_date__gte=today
    ).order_by("start_date")[:3]


def get_all_holiday_dates():
    return Holiday.objects.all()


def get_available_projects_count():
    return Project.objects.count()
