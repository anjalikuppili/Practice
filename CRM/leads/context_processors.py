from .models import Project
from .models import Lead
from django.core.cache import cache


def all_projects(request):

    projects = cache.get("all_projects")

    if projects is None:
        projects = list(
            Project.objects.all().order_by("project_name")
        )
        cache.set("all_projects", projects, timeout=300)

    return {
        "global_projects": projects,

        "LEAD_STATUS_CHOICES": Lead.STATUS_CHOICES,
        "LEAD_PRIORITY_CHOICES": Lead.PRIORITY_CHOICES,
        "LEAD_SOURCE_CHOICES": Lead.SOURCE_CHOICES,
        "LEAD_SERVICE_CHOICES": Lead.SERVICE_CHOICES,
    }