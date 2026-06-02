import json
import os
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from django.db import transaction
from django.db.models import Count, Q, Sum, Case, When, IntegerField, F, Value
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from add_employee.models import Employee
from tasks.models import *
from .forms import ChatForm, LeadsForm
from .models import *
from .utils import get_exam_results
from .cache_utils import (
    bump_leads_cache,
    get_leads_version,
    bump_dashboard_cache,
    get_dashboard_version,
    clear_invoice_cache,
    get_invoice_version,
)

@login_required
def leads(request):
    user = request.user
   
    version = get_leads_version(user)
    cache_key = f"leads:{user.id}:{user.role}:{version}:{request.GET.urlencode()}"
    cached_data = cache.get(cache_key)

    if cached_data:
        return render(request, "leads.html", cached_data)

    created_by = request.GET.get("created_by")  # <-- added

    # NORMAL ACCESS RULES
    if user.role.lower() == "admin":
        qs = Lead.objects.select_related("employee", "project", "created_by")
    else:
        qs = Lead.objects.select_related("employee", "project", "created_by").filter(created_by=user)

    # ADMIN → FILTER BASED ON SELECTED TELECALLER
    if user.role.lower() == "admin" and created_by:
        qs = qs.filter(created_by_id=created_by)

    qs = qs.order_by("-created_at")
 
    q           = request.GET.get("q", "").strip()
    status      = request.GET.get("status", "").strip()
    employee_id = request.GET.get("employee", "").strip()
    service     = request.GET.get("service", "").strip()
    priority    = request.GET.get("priority", "").strip()
    date_filter = request.GET.get("date_filter", "").strip()
    special     = request.GET.get("special", "").strip()
 
    # Default lead_type = "all"
    lead_type = request.GET.get("lead_type", "").strip() or "all"
 
    if lead_type != "all":
        qs = qs.filter(lead_type=lead_type)
 
    if q:
        qs = qs.filter(
            Q(client_name__icontains=q) |
            Q(client_number__icontains=q) |
            Q(client_mail__icontains=q) |
            Q(lead_name__icontains=q) |
            Q(source__icontains=q)
        )
 
 
    if status:
        qs = qs.filter(status__iexact=status)
 
    if employee_id:
        qs = qs.filter(employee__id=employee_id)
 
    if service:
        qs = qs.filter(service_interested__iexact=service)
 
    if priority:
        qs = qs.filter(priority__iexact=priority)
 
 
    # Use IST (Asia/Kolkata) date boundaries for filtering so 'today' matches IST
    try:
        ist_tz = ZoneInfo("Asia/Kolkata")
    except Exception:
        ist_tz = timezone.get_default_timezone() or ZoneInfo("UTC")
 
    now_ist = datetime.now(tz=ist_tz)
    start_of_today_ist = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
 
    if date_filter == "today":
        start_utc = start_of_today_ist.astimezone(ZoneInfo("UTC"))
        end_utc = (start_of_today_ist + timedelta(days=1)).astimezone(ZoneInfo("UTC"))
        qs = qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
    elif date_filter == "yesterday":
        start_ist = start_of_today_ist - timedelta(days=1)
        start_utc = start_ist.astimezone(ZoneInfo("UTC"))
        end_utc = start_of_today_ist.astimezone(ZoneInfo("UTC"))
        qs = qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
    elif date_filter == "7":
        # last 7 days including today
        start_ist = start_of_today_ist - timedelta(days=6)
        start_utc = start_ist.astimezone(ZoneInfo("UTC"))
        end_utc = (start_of_today_ist + timedelta(days=1)).astimezone(ZoneInfo("UTC"))
        qs = qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
    elif date_filter == "30":
        # last 30 days including today
        start_ist = start_of_today_ist - timedelta(days=29)
        start_utc = start_ist.astimezone(ZoneInfo("UTC"))
        end_utc = (start_of_today_ist + timedelta(days=1)).astimezone(ZoneInfo("UTC"))
        qs = qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
 
    if special == "urgent":
        qs = qs.filter(priority="High", next_followup__lte=timezone.now().date())
 
    elif special == "lost":
        qs = qs.filter(
            Q(remark__icontains="budget") |
            Q(remark__icontains="lost") |
            Q(status="Not Interested")
        )
 
    elif special == "archives":
        cutoff = timezone.now() - timedelta(days=90)
        qs = qs.filter(status="Closed", created_at__lte=cutoff)

    counts = (
        qs.values("lead_type")
        .annotate(count=Count("id"))
    )

    count_map = {item["lead_type"]: item["count"] for item in counts}

    client_count = count_map.get("client", 0)
    student_count = count_map.get("student", 0)
    graduate_count = count_map.get("graduate", 0)

    total_all = client_count + student_count + graduate_count

    page_number = request.GET.get("page", 1)
    page_size = 50

    if lead_type == "client":
        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_number)
        leads_client = page_obj
        leads_student = []
        leads_graduate = []
        all_leads = []
    elif lead_type == "student":
        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_number)
        leads_student = page_obj
        leads_client = []
        leads_graduate = []
        all_leads = []
    elif lead_type == "graduate":
        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_number)
        leads_graduate = page_obj
        leads_client = []
        leads_student = []
        all_leads = []
    else:
        paginator = Paginator(qs, page_size)
        page_obj = paginator.get_page(page_number)
        all_leads = page_obj
        leads_client = []
        leads_student = []
        leads_graduate = []

    employees = cache.get("employees_list")
    if not employees:
        employees = list(
            Employee.objects
            .exclude(role__iexact="admin")
            .values("id", "first_name", "last_name")
            .order_by("first_name")
        )
        cache.set("employees_list", employees, timeout=300)

    statuses = [s[0] for s in Lead.STATUS_CHOICES]
    services = [s[0] for s in Lead.SERVICE_CHOICES]
    priorities = ["High", "Medium", "Low"]

    global_projects = cache.get("projects_list")
    if not global_projects:
        global_projects = list(
            Project.objects
            .values("id", "project_name")
            .order_by("project_name")
        )
        cache.set("projects_list", global_projects, timeout=300)
 
 
    query_params = request.GET.copy()
    if 'page' in query_params:
        del query_params['page']
    query_string = query_params.urlencode()
 
    context = {
        "leads_client": leads_client,
        "leads_student": leads_student,
        "leads_graduate": leads_graduate,
        "leads": all_leads,
        "page_obj": page_obj,
        "query_string": query_string,
 
        "employees": employees,
        "statuses": statuses,
        "services": services,
        "priorities": priorities,
        "global_projects": global_projects,
 
        "total_all": total_all,
        "client_count": client_count,
        "student_count": student_count,
        "graduate_count": graduate_count,
 
        "filter_values": {
            "q": q,
            "status": status,
            "employee": employee_id,
            "service": service,
            "priority": priority,
            "date_filter": date_filter,
            "special": special,
            "lead_type": lead_type,
        },
        "Lead": Lead,
    }
    cache.set(cache_key, context, timeout=30)

 
    return render(request, "leads.html", context)
  


@login_required
def add_lead(request):
    if request.method == "POST":
        try:
            with transaction.atomic():
                # ------------------------------
                # Duplicate submission guard (race-condition mitigation)
                # ------------------------------
                lead_type = request.POST.get("lead_type")
                created_by = request.user
                
                # Used only for duplicate-submission protection
                client_number = (
                    request.POST.get("client_number")
                    or request.POST.get("student_number")
                    or request.POST.get("grad_number")
                    or ""
                ).strip()

                # If we can't compute a stable dedupe key, fall through (current behavior)
                if client_number:
                    # 1. ATOMIC CACHE LOCK (Fastest path for double-clicks)
                    # This prevents most race conditions before hitting the DB
                    lock_key = f"lock_lead_add_{created_by.id}_{client_number}"
                    if not cache.add(lock_key, "locked", timeout=12):
                        return JsonResponse(
                            {
                                "success": False,
                                "error": "Duplicate submission detected",
                            }
                        )

                    # 2. TRANSACTIONAL RE-CHECK (Safety re-check inside atomic block)
                    # Duplicate prevention window (seconds)
                    dedupe_window_seconds = 12
                    cutoff = timezone.now() - timedelta(seconds=dedupe_window_seconds)

                    # Use select_for_update to ensure we see the most committed data
                    # and potentially lock the range if the DB supports it.
                    duplicate_exists = Lead.objects.filter(
                        client_number=client_number,
                        created_by=created_by,
                        created_at__gte=cutoff,
                    ).exists()

                    if duplicate_exists:
                        return JsonResponse(
                            {
                                "success": False,
                                "error": "Duplicate submission detected",
                            }
                        )
            lead_type = request.POST.get("lead_type")
 
            status = (
                request.POST.get("client_status")
                or request.POST.get("student_status")
                or request.POST.get("grad_status")
                or "Assigned"
            )
 
            priority = (
                request.POST.get("client_priority")
                or request.POST.get("student_priority")
                or request.POST.get("grad_priority")
                or "Medium"
            )
 
             # STATE
            client_state = request.POST.get("client_state")
            student_state = request.POST.get("student_state")
            grad_state = request.POST.get("grad_state")
 
            branch = client_state or student_state or grad_state
 
            # MANUAL STATE IF OTHERS
            if branch == "Others":
                branch = (
                    request.POST.get("client_state_other")
                    or request.POST.get("student_state_other")
                    or request.POST.get("grad_state_other")
                )
 
 
            client_city = request.POST.get("client_city")
            student_city = request.POST.get("student_city")
            grad_city = request.POST.get("grad_city")
 
            city = client_city or student_city or grad_city
 
            # If city = Others, get manual input
            if city == "Others":
                city = (
                    request.POST.get("client_city_other")
                    or request.POST.get("student_city_other")
                    or request.POST.get("grad_city_other")
                )
 
            contact_details = (
                request.POST.get("client_address")
                or request.POST.get("student_address")
                or request.POST.get("grad_address")
            )
 
            project_id = request.POST.get("project") or None
            employee_id = request.POST.get("client_employee") or None
 
            lead = Lead(
                lead_type=lead_type,
                status=status,
                priority=priority,
                branch=branch,
                city=city,
                contact_details=contact_details,
                project_id=project_id,
                employee_id=employee_id,
                created_by=request.user,
 
            )
 
            if lead_type == "client":
                lead.client_name = request.POST.get("client_name")
                lead.client_mail = request.POST.get("client_mail")
                lead.client_number = request.POST.get("client_number")
 
                #lead.source = request.POST.get("client_source")
                client_interest = request.POST.get("client_interest")
                if client_interest == "Others":
                    client_interest = request.POST.get("client_interest_other")
                
                lead.service_interested = client_interest
                lead.client_call_type = request.POST.get("client_call_type")
                lead.employee_code = request.POST.get("client_employee_id")
 
            elif lead_type == "student":
                lead.client_name = request.POST.get("student_name")
                lead.client_mail = request.POST.get("student_email")
                lead.client_number = request.POST.get("student_number")
                lead.client_educational_details=request.POST.get("student_educational_details")
                lead.passedout_year = request.POST.get("student_passedout_year")

                student_course = request.POST.get("client_course_interested")
                if student_course == "Others":
                    student_course = request.POST.get("student_interest_other")
                
                lead.client_course_interested = student_course
 
                #lead.source = request.POST.get("student_source")
                lead.service_interested = request.POST.get("student_course")
                lead.client_call_type = request.POST.get("student_call_type")
 
            elif lead_type == "graduate":
                lead.client_name = request.POST.get("grad_name")
                lead.client_mail = request.POST.get("grad_email")
                lead.client_number = request.POST.get("grad_number")
                lead.client_educational_details=request.POST.get("grad_educational_details")
                lead.passedout_year = request.POST.get("graduate_passedout_year")

                grad_course = request.POST.get("grad_course_interested")
 
                if grad_course == "Others":
                    grad_course = request.POST.get("grad_interest_other")  
 
                lead.client_course_interested = grad_course
 
 
                #lead.source = request.POST.get("grad_source")
                lead.service_interested = request.POST.get("grad_course")
                lead.client_call_type = request.POST.get("grad_call_type")


            lead.description = request.POST.get("description")
            # UNIVERSAL SOURCE HANDLER (client / student / graduate)
            selected_source = (
                request.POST.get("client_source")
                or request.POST.get("student_source")
                or request.POST.get("grad_source")
            )

            other_source = (
                request.POST.get("client_source_other")
                or request.POST.get("student_source_other")
                or request.POST.get("grad_source_other")
            )

            # If user selected "other", use custom text
            if selected_source == "Others":
                final_source = other_source
            else:
                final_source = selected_source

                lead.source = final_source

                lead.save()

            bump_leads_cache(request.user.id)
            bump_dashboard_cache(request.user.id)

            return JsonResponse({
                "success": True,
                "lead_id": lead.id,
                "lead_type": lead.lead_type,
                "client_name": lead.client_name,
                "client_number": lead.client_number,
                "service_interested": lead.service_interested,
                "project_name": lead.project.project_name if lead.project else "",
            })
 
        except Exception as e:
            return JsonResponse({"success": False, "error": str(e)})
 
    return render(request, "add_lead.html", {"Lead": Lead})
 

 
@login_required
def update_lead_status(request, lead_id):
    if request.method == "POST":
        try:
            new_status = request.POST.get("status")
 
 
            if request.user.role.lower() == "admin":
                lead = get_object_or_404(Lead, id=lead_id)
            else:
                lead = get_object_or_404(Lead, id=lead_id, created_by=request.user)
            
            lead.status = new_status
            lead.save()
            bump_leads_cache(request.user.id)
            bump_dashboard_cache(request.user.id)
 
            return JsonResponse({"success": True, "status": new_status})
        except Exception as e:
            return JsonResponse({"success": False, "error": str(e)})
    return JsonResponse({"success": False, "error": "Invalid request"})




@require_POST
@login_required
def update_lead_field(request):
    data = json.loads(request.body)
    if request.user.role.lower() == "admin":
        lead = get_object_or_404(Lead, id=data.get("id"))
    else:
        lead = get_object_or_404(Lead, id=data.get("id"), created_by=request.user)

    lead.client_name = data.get("client_name")
    lead.client_mail = data.get("client_mail")
    lead.client_number = data.get("client_number")
    lead.status = data.get("status")
    lead.priority = data.get("priority")
    lead.description = data.get("description")

    course = data.get("course_interested")

    if lead.lead_type == "graduate":
        lead.grad_course_interested = course
    else:
        lead.client_course_interested = course

    lead.save()

    bump_leads_cache(request.user.id)
    bump_dashboard_cache(request.user.id)
    return JsonResponse({"success": True})




@login_required  
def api_get_lead(request, lead_id):
    try:
        if request.user.role.lower() == "admin":
            lead = Lead.objects.get(id=lead_id)
        else:
            lead = Lead.objects.get(id=lead_id, created_by=request.user)
    except Lead.DoesNotExist:
        return JsonResponse({"error": "Lead not found or access denied"}, status=404)

   

    if lead.lead_type == "graduate":
        course = lead.grad_course_interested
    elif lead.lead_type == "student":
        course = lead.client_course_interested
    else:
        course = ""

    data = {
        "id": lead.id,
        "client_name": lead.client_name,
        "client_mail": lead.client_mail,
        "client_number": lead.client_number,
        "status": lead.status,
        "priority": lead.priority,
        "description": lead.description or "",
        "lead_type": lead.lead_type,
        "course_interested": course,  
    }

    return JsonResponse(data)






@login_required
def delete_lead(request, id):
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "Invalid request"}, status=400)
 
    #  Only admin allowed
    if request.user.role.lower() != "admin":
        return JsonResponse({"success": False, "error": "Permission denied"}, status=403)
 
    lead = get_object_or_404(Lead, id=id)
    lead.delete()
 
    bump_leads_cache(request.user.id)
    bump_dashboard_cache(request.user.id)
    return JsonResponse({"success": True})


#  LEADS HTML ONLY LOGIC ABOVE (leads.html)


@login_required
def leads_report(request):
    user = request.user

    lead_type = request.GET.get("lead_type", "client")
    date_filter = request.GET.get("date_filter", "")

    # ============================
    # BASE QUERYSET
    # ============================
    if user.role.lower() == "admin":
        qs_full = Lead.objects.all()
    else:
        qs_full = Lead.objects.filter(created_by=user)


    counts = qs_full.values("lead_type").annotate(count=Count("id"))
    count_map = {c["lead_type"]: c["count"] for c in counts}

    total_all = (
            count_map.get("client", 0)
            + count_map.get("student", 0)
            + count_map.get("graduate", 0)
        )
    qs = qs_full.filter(lead_type=lead_type)

    # ============================
    # DATE FILTER
    # ============================
    if date_filter == "today":
        today = timezone.now().date()
        qs = qs.filter(created_at__date=today)

    elif date_filter == "yesterday":
        yesterday = timezone.now().date() - timedelta(days=1)
        qs = qs.filter(created_at__date=yesterday)

    elif date_filter == "7":
        last_7 = timezone.now() - timedelta(days=7)
        qs = qs.filter(created_at__gte=last_7)

    elif date_filter == "30":
        last_30 = timezone.now() - timedelta(days=30)
        qs = qs.filter(created_at__gte=last_30)

    # ============================
    # CLIENT
    # ============================
    client_qs = qs.filter(lead_type="client")

    client_agg = client_qs.aggregate(
        total=Count("id"),
        inbound=Count("id", filter=Q(client_call_type="Inbound")),
        outbound=Count("id", filter=Q(client_call_type="Outbound")),
        high=Count("id", filter=Q(priority="High")),
        medium=Count("id", filter=Q(priority="Medium")),
        low=Count("id", filter=Q(priority="Low")),
        closed=Count("id", filter=Q(status="Closed")),
    )

    client = {
        **client_agg,
        "cities": client_qs.values("city").distinct().count(),
        "states": client_qs.values("branch").distinct().count(),
        "total_projects": Project.objects.count(),
    }

    # ============================
    # STUDENT
    # ============================
    student_qs = qs.filter(lead_type="student")


    student_agg = student_qs.aggregate(
        total=Count("id"),
        inbound=Count("id", filter=Q(client_call_type="Inbound")),
        outbound=Count("id", filter=Q(client_call_type="Outbound")),
        closed=Count("id", filter=Q(status="Closed")),
        high=Count("id", filter=Q(priority="High")),
        low=Count("id", filter=Q(priority="Low")),
        interested=Count("id", filter=Q(status="Interested")),
        registered=Count("id", filter=Q(status="Closed")),
        java_reg=Count("id", filter=Q(client_course_interested="Java")),
        python_reg=Count("id", filter=Q(client_course_interested="Python")),
        ui=Count("id", filter=Q(client_course_interested="Ui/UX Designing")),
        testing=Count("id", filter=Q(client_course_interested="Testing")),
        react=Count("id", filter=Q(client_course_interested="ReactJS")),
        graphic=Count("id", filter=Q(client_course_interested="Graphic Designing")),
        android=Count("id", filter=Q(client_course_interested="Android Development")),
        js=Count("id", filter=Q(client_course_interested="JavaScript")),
        php=Count("id", filter=Q(client_course_interested="PHP")),
    )
    student = student_agg

    # ============================
    # GRADUATE
    # ============================
    graduate_qs = qs.filter(lead_type="graduate")

    graduate_agg = graduate_qs.aggregate(
        total=Count("id"),
        inbound=Count("id", filter=Q(client_call_type="Inbound")),
        outbound=Count("id", filter=Q(client_call_type="Outbound")),
        closed=Count("id", filter=Q(status="Closed")),
        qualified=Count("id", filter=Q(client_educational_details="Qualified")),
        not_qualified=Count("id", filter=~Q(client_educational_details="Qualified")),
        java_reg=Count("id", filter=Q(client_course_interested="Java")),
        python_reg=Count("id", filter=Q(client_course_interested="Python")),
        ui=Count("id", filter=Q(client_course_interested="Ui/UX Designing")),
        testing=Count("id", filter=Q(client_course_interested="Testing")),
        react=Count("id", filter=Q(client_course_interested="ReactJS")),
        graphic=Count("id", filter=Q(client_course_interested="Graphic Designing")),
        android=Count("id", filter=Q(client_course_interested="Android Development")),
        js=Count("id", filter=Q(client_course_interested="JavaScript")),
        php=Count("id", filter=Q(client_course_interested="PHP")),
        interested=Count("id", filter=Q(status="Interested")),
        registered=Count("id", filter=Q(status="Closed")),
    )
    graduate = graduate_agg
    # ============================
    # BDM REPORT (SAFE OPTIMIZED)
    # ============================

    if user.role == 'admin':
        employees = Employee.objects.filter(
            role__in=["tele_caller"]
        ).order_by("first_name")
    else:
        employees = [user]

    # Load all relevant stats ONCE via DB aggregation
    bdm_stats = qs_full.filter(created_by__isnull=False).values("created_by_id").annotate(
        total_picked=Count("id"),
        closed=Count("id", filter=Q(status="Closed")),
        reopened=Count("id", filter=Q(status="Follow-up")),
    )

    # Group by employee
    bdm_map = {
        item["created_by_id"]: {
            "total_picked": item["total_picked"],
            "closed": item["closed"],
            "reopened": item["reopened"],
        }
        for item in bdm_stats
    }


    bdm_report = []

    for emp in employees:
        data = bdm_map.get(emp.id, {})

        total_picked = data.get("total_picked", 0)
        closed = data.get("closed", 0)
        reopened = data.get("reopened", 0)

        closing_percentage = (closed / total_picked * 100) if total_picked else 0

        bdm_report.append({
            "employee": emp,
            "total_picked": total_picked,
            "reopened": reopened,
            "closed": closed,
            "closing_percentage": round(closing_percentage, 2),
        })

    total_telecallers = Employee.objects.filter(role="tele_caller").count()

    return render(request, "leads_report.html", {
        "total_all": total_all,
        "client": client,
        "student": student,
        "graduate": graduate,
        "bdm_report": bdm_report,
        "selected_type": lead_type,
        "total_telecallers": total_telecallers,
        "now": timezone.now(),
    })

@login_required
@require_POST
def update_lead_project(request, lead_id):
    """
    Secure AJAX endpoint to set/clear lead.project
    Expects POST with 'project_id' (empty to clear).
    """
    project_id = request.POST.get('project_id', '').strip()
 
    if request.user.role.lower() == "admin":
        lead = get_object_or_404(Lead, id=lead_id)
    else:
        lead = get_object_or_404(Lead, id=lead_id, created_by=request.user)
 
    if not project_id:
        lead.project = None
        lead.save(update_fields=['project'])
        bump_leads_cache(request.user.id)
        bump_dashboard_cache(request.user.id)
        return JsonResponse({'success': True, 'message': 'Project cleared'})
 
    try:
        project = Project.objects.get(id=project_id)
    except Project.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Project not found'}, status=404)
 
    lead.project = project
    lead.save(update_fields=['project'])
    bump_leads_cache(request.user.id)
    bump_dashboard_cache(request.user.id)
    return JsonResponse({'success': True, 'message': 'Project assigned'})
@csrf_exempt
@login_required
def assign_lead(request, pk):
    if request.method == 'POST':
        lead = get_object_or_404(Lead, pk=pk)
        emp_id = request.POST.get('employee_id')
        employee = get_object_or_404(Employee, pk=emp_id)
 
        if lead.status != "Assigned":
            lead.employee = employee
            lead.status = "Assigned"
            lead.save()
 
            employee.total_leads_picked += 1
            employee.save(update_fields=['total_leads_picked'])
 
            bump_leads_cache()
            bump_dashboard_cache()

        return JsonResponse({'success': True})
 
    return JsonResponse({'success': False})

 
@csrf_exempt
def create_lead(request):
    if request.method == 'POST':
        name = request.POST.get('client_name')
        number = request.POST.get('client_number')
        email = request.POST.get('client_mail')
        source = request.POST.get('source')
        service = request.POST.get('service_interested')
        city = request.POST.get('city')
        project_id = request.POST.get('project')  
        # Create Lead record
        lead = Lead.objects.create(
            client_name=name,
            client_number=number,
            client_mail=email,
            source=source,
            service_interested=service,
            city=city,
            lead_name=f"Lead - {name}",
            status="Follow-up",
            branch="Head Office",
            contact_details="Not provided",
            created_at=timezone.now(),
        )
 
        # Assign project if selected
        if project_id:
            try:
                project = Project.objects.get(id=project_id)
                lead.project = project
                lead.save(update_fields=["project"])
            except Project.DoesNotExist:
                pass
 
        bump_leads_cache()
        bump_dashboard_cache()
        return JsonResponse({'success': True})
   
    return JsonResponse({'success': False, 'error': 'Invalid request method'})
 
 
 
 
 
@login_required
def leads_list(request):
    if request.user.role.lower() == "admin":
        leads = Lead.objects.all().select_related('employee')
    else:
        leads = Lead.objects.filter(created_by=request.user).select_related('employee')
 
    # Date filter
    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')
 
    if from_date:
        leads = leads.filter(created_at__date__gte=parse_date(from_date))
    if to_date:
        leads = leads.filter(created_at__date__lte=parse_date(to_date))
 
    context = {
        'leads': leads,
        'from_date': from_date,
        'to_date': to_date,
    }
    return render(request, 'leads_list.html', context)
 
# Handle remark via AJAX
@login_required
def add_remark(request):
    if request.method == 'POST':
        lead_id = request.POST.get('lead_id')
        remark_text = request.POST.get('remark')
 
        try:
            if request.user.role.lower() == "admin":
                lead = Lead.objects.get(id=lead_id)
            else:
                lead = Lead.objects.get(id=lead_id, created_by=request.user)
            
            lead.remark = remark_text
            lead.save()
            return JsonResponse({'success': True, 'lead_id': lead.id, 'remark': lead.remark})
        except Lead.DoesNotExist:
            return JsonResponse({'success': False})
    return JsonResponse({'success': False})
 

@login_required
def telecaller_dashboard(request):
    
    return render(request, 'telecaller_dashboard.html')
   
@login_required
def dashboard_data_api(request):
    user = request.user
    date_filter = request.GET.get("date_filter", "")

    version = get_dashboard_version(user)
    cache_key = f"dashboard:{user.id}:{date_filter}:{version}"

    cached = cache.get(cache_key)
    if cached:
        return JsonResponse(cached)
 
    # ----------------------------------
    # SAME BASE QUERYSET AS leads()
    # ----------------------------------
    if user.role.lower() == "admin":
        base_qs = Lead.objects.all()
    else:
        base_qs = Lead.objects.filter(created_by=user)
 
    # ----------------------------------
    # IST DATE SETUP (same behavior)
    # ----------------------------------
    try:
        ist_tz = ZoneInfo("Asia/Kolkata")
    except Exception:
        ist_tz = timezone.get_default_timezone()
 
    # ----------------------------------
    # DATE FILTERING (✅ CORRECT PLACE)
    # ----------------------------------
    date_filter = request.GET.get("date_filter", "").strip()
 
    now_ist = datetime.now(tz=ist_tz)
    start_of_today_ist = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
 
    if date_filter == "today":
        start_utc = start_of_today_ist.astimezone(ZoneInfo("UTC"))
        end_utc = (start_of_today_ist + timedelta(days=1)).astimezone(ZoneInfo("UTC"))
        base_qs = base_qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
    elif date_filter == "yesterday":
        start_ist = start_of_today_ist - timedelta(days=1)
        start_utc = start_ist.astimezone(ZoneInfo("UTC"))
        end_utc = start_of_today_ist.astimezone(ZoneInfo("UTC"))
        base_qs = base_qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
    elif date_filter == "7":
        start_ist = start_of_today_ist - timedelta(days=6)
        start_utc = start_ist.astimezone(ZoneInfo("UTC"))
        end_utc = (start_of_today_ist + timedelta(days=1)).astimezone(ZoneInfo("UTC"))
        base_qs = base_qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
    elif date_filter == "30":
        start_ist = start_of_today_ist - timedelta(days=29)
        start_utc = start_ist.astimezone(ZoneInfo("UTC"))
        end_utc = (start_of_today_ist + timedelta(days=1)).astimezone(ZoneInfo("UTC"))
        base_qs = base_qs.filter(created_at__gte=start_utc, created_at__lt=end_utc)
 
    # ----------------------------------
    # OVERALL LEADS (AFTER FILTER ✅)
    # ----------------------------------
    overall_leads_count = base_qs.count()
 
    response = {}
 
    for lead_type in ["client", "student", "graduate"]:
        qs = base_qs.filter(lead_type=lead_type)


        agg = qs.aggregate(
            total_leads=Count("id"),
            followups=Count("id", filter=Q(status="Follow-up")),
        )

        base_counts = {
            "total_leads": agg["total_leads"],
            "overall_leads": overall_leads_count,
            "student_followups": agg["followups"],
            "open_tickets": agg["followups"],
        }
        if lead_type == "client":
            agg_client = qs.aggregate(
                interested=Count("id", filter=Q(status="Interested")),
                not_interested=Count("id", filter=Q(status="Not Interested")),
                closed=Count("id", filter=Q(status="Closed")),
                followups=Count("id", filter=Q(status="Follow-up")),
            )

            extra_counts = {
                "total_projects": Project.objects.filter(leads__in=qs).distinct().count(),  # keep
                "interested_clients": agg_client["interested"],
                "not_interested": agg_client["not_interested"],
                "active_clients": agg_client["closed"],
                "today_followups": agg_client["followups"],
            }

        elif lead_type == "student":
            courses = qs.exclude(client_course_interested__isnull=True).exclude(
                client_course_interested=""
            ).values_list("client_course_interested", flat=True).distinct()

            agg_student = qs.aggregate(
                interested=Count("id", filter=Q(status="Interested")),
                closed=Count("id", filter=Q(status="Closed")),
                not_interested=Count("id", filter=Q(status="Not Interested")),
            )

            course_count = courses.count()

            extra_counts = {
                "student_total_courses": course_count,
                "active_courses": course_count,
                "interested_students": agg_student["interested"],
                "joined_students": agg_student["closed"],
                "not_interested": agg_student["not_interested"],
            }

        else:  # graduate
            courses = qs.exclude(client_course_interested__isnull=True).exclude(
                client_course_interested=""
            ).values_list("client_course_interested", flat=True).distinct()

            agg_grad = qs.aggregate(
                followups=Count("id", filter=Q(status="Follow-up")),
                interested=Count("id", filter=Q(status="Interested")),
                closed=Count("id", filter=Q(status="Closed")),
                not_interested=Count("id", filter=Q(status="Not Interested")),
            )

            course_count = courses.count()

            extra_counts = {
                "graduate_total_courses": course_count,
                "grad_followups": agg_grad["followups"],
                "interested_graduates": agg_grad["interested"],
                "joined_graduates": agg_grad["closed"],
                "not_interested": agg_grad["not_interested"],
            }
        # ===== NEW: ANALYTICS =====

        # Lead sources
        source_data = (
            qs.exclude(source__isnull=True)
            .exclude(source="")
            .values("source")
            .annotate(count=Count("id"))
            .order_by("-count")
        )

        source_labels = [s["source"] for s in source_data]
        source_values = [s["count"] for s in source_data]

        # Course / Service demand
        if lead_type == "client":
            demand_data = (
                qs.exclude(service_interested__isnull=True)
                .exclude(service_interested="")
                .values("service_interested")
                .annotate(count=Count("id"))
                .order_by("-count")
            )

            demand_labels = [d["service_interested"] for d in demand_data]
            demand_values = [d["count"] for d in demand_data]

        else:
            demand_data = (
                qs.exclude(client_course_interested__isnull=True)
                .exclude(client_course_interested="")
                .values("client_course_interested")
                .annotate(count=Count("id"))
                .order_by("-count")
            )

            demand_labels = [d["client_course_interested"] for d in demand_data]
            demand_values = [d["count"] for d in demand_data]

        analytics = {
            "source_labels": source_labels,
            "source_values": source_values,
            "demand_labels": demand_labels,
            "demand_values": demand_values,
        }

        response[lead_type] = {
            "base": base_counts,
            "extra": extra_counts,
            "analytics": analytics,   # NEW
        }
    cache.set(cache_key, response, timeout=20)
    
    return JsonResponse(response)
 
 
 


@login_required
def invoice_list(request):
 
    # ---------- AJAX LEAD AUTOFILL ----------
    lead_id = request.GET.get("lead_id")
    if lead_id:
        try:
            if request.user.role.lower() == "admin":
                lead = Lead.objects.get(id=lead_id)
            else:
                lead = Lead.objects.get(id=lead_id, created_by=request.user)
                
            data = {
                "name": lead.client_name,
                "email": lead.client_mail,
                "phone": lead.client_number,
                "city": lead.city,
                "lead_type": lead.lead_type,
                "course": lead.client_course_interested,
                "batch": lead.client_educational_details,
            }
            return JsonResponse({"success": True, "data": data})
        except Lead.DoesNotExist:
            return JsonResponse({"success": False, "error": "Lead not found or access denied"})
 
    # FIX START
    # Include role in cache key so telecaller and admin never share a cached response
    version = get_invoice_version(request.user)
    cache_key = f"invoices:{request.user.id}:{request.user.role}:{version}:{request.GET.urlencode()}"
    cached = cache.get(cache_key)

    if cached:
        return render(request, "invoice_list.html", cached)
    # FIX END

    # ---------- COMMON DATA ----------
    # Reuse shared caches for static dropdown data (same pattern as leads() view)
    projects = cache.get("projects_list")
    if not projects:
        projects = list(Project.objects.only("id", "project_name").order_by("project_name"))
        cache.set("projects_list", projects, timeout=300)

    # Role-based lead filtering for invoice dropdowns:
    # request.user IS the Employee instance (Employee extends AbstractUser)
    if request.user.role.lower() == "admin":
        leads = Lead.objects.only("id", "client_name", "lead_type")
    else:
        leads = Lead.objects.filter(created_by=request.user).only("id", "client_name", "lead_type")

    employees = cache.get("employees_list")
    if not employees:
        employees = list(
            Employee.objects
            .only("id", "first_name", "last_name")
            .order_by("first_name")
        )
        cache.set("employees_list", employees, timeout=300)
    # ---------- UI STATE ----------
    active_tab = request.GET.get("tab", "client")     # client | student
    selected_status = request.GET.get("status", "all")
    sort = request.GET.get("sort")
 
    # ---------- BASE QUERYSET (BY TAB) ----------
    if active_tab == "student":
        base_qs = Invoice.objects.select_related("assigned_to", "lead", "project").prefetch_related("payments").filter(lead__lead_type="student")
    elif active_tab == "client":
        base_qs = Invoice.objects.select_related("assigned_to", "lead", "project").prefetch_related("payments").filter(lead__lead_type="client")
    else:
        base_qs = Invoice.objects.select_related("assigned_to", "lead", "project").prefetch_related("payments").filter(lead__lead_type="graduate")

    # ---------- ROLE-BASED FILTER ----------
    # request.user IS the Employee instance (Employee extends AbstractUser)
    # Lead.created_by is a FK to Employee — so this comparison is direct and correct
    if request.user.role.lower() != "admin":
        base_qs = base_qs.filter(lead__created_by=request.user)

    # ---------- STATUS FILTER ----------
    if selected_status == "not_paid":
        invoices_qs = base_qs.filter(payment_status="Not Paid")
    elif selected_status == "partly_paid":
        invoices_qs = base_qs.filter(payment_status="Partly Paid")
    elif selected_status == "paid":
        invoices_qs = base_qs.filter(payment_status="Paid")
    else:
        invoices_qs = base_qs

    invoices_qs = invoices_qs.order_by("-created_at")


        # ---------- FORCE SINGLE EVALUATION ----------
    from django.core.paginator import Paginator

    paginator = Paginator(invoices_qs, 5)  # 25 per page

    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    client_invoices = page_obj if active_tab == "client" else []
    student_invoices = page_obj if active_tab == "student" else []
    graduate_invoices = page_obj if active_tab == "graduate" else []
    # ---------- DYNAMIC COUNTS (PER TAB) ----------
    counts = base_qs.aggregate(
        total_all=Count("id"),
        total_notpaid=Count("id", filter=Q(payment_status="Not Paid")),
        total_partly=Count("id", filter=Q(payment_status="Partly Paid")),
        total_paid=Count("id", filter=Q(payment_status="Paid")),
    )

    total_all = counts["total_all"]
    total_notpaid = counts["total_notpaid"]
    total_partly = counts["total_partly"]
    total_paid = counts["total_paid"]
    # ---------- NEXT INVOICE NUMBER ----------
    # FIX START
    last_invoice_number = Invoice.objects.values_list("invoice_number", flat=True).order_by("-id").first()
    if last_invoice_number and last_invoice_number.isdigit():
        next_invoice_number = str(int(last_invoice_number) + 1)
    # FIX END
    else:
        next_invoice_number = "1"
 
    # ---------- CONTEXT ----------
    context = {
        "client_invoices": client_invoices,
        "student_invoices": student_invoices,
        "graduate_invoices": graduate_invoices,
        "context_page_obj": page_obj,
 
        "projects": projects,
        "leads": leads,
        "employees": employees,
 
        "active_tab": active_tab,
        "selected_status": selected_status,
 
        "total_all": total_all,
        "total_notpaid": total_notpaid,
        "total_partly": total_partly,
        "total_paid": total_paid,
 
        "next_invoice_number": next_invoice_number,
        "now": timezone.now(),
    }
 
    cache.set(cache_key, context, timeout=30)
    return render(request, "invoice_list.html", context)


def generate_unique_invoice_number():
    while True:
        number = str(random.randint(1000000000, 9999999999))  # 10-digit number
        if not Invoice.objects.filter(invoice_number=number).exists():
            return number
        
@login_required
def add_invoice(request):
    if request.method == "POST":
        try:
            invoice_for = request.POST.get("invoice_for")  # "client" or "student"

            with transaction.atomic():
                # --------------------------------------------------
                # Duplicate submission guard (same pattern as add_lead)
                # Blocks accidental double-clicks within 12 seconds
                # --------------------------------------------------
                client_phone = (request.POST.get("client_phone") or "").strip()
                total_amount_raw = (request.POST.get("total_amount") or "0").strip()

                if client_phone and total_amount_raw:
                    # 1. ATOMIC CACHE LOCK
                    lock_key = f"lock_invoice_add_{client_phone}_{total_amount_raw}"
                    if not cache.add(lock_key, "locked", timeout=12):
                        return JsonResponse(
                            {"success": False, "error": "Duplicate invoice detected. Please wait a moment before retrying."},
                            status=409,
                        )

                    # 2. TRANSACTIONAL RE-CHECK
                    dedupe_cutoff = timezone.now() - timedelta(seconds=12)
                    duplicate_exists = Invoice.objects.filter(
                        client_phone=client_phone,
                        total_amount=total_amount_raw,
                        created_at__gte=dedupe_cutoff,
                    ).exists()

                    if duplicate_exists:
                        # For invoice, we keep the original error format but inside atomic
                        return JsonResponse(
                            {"success": False, "error": "Duplicate invoice detected. Please wait a moment before retrying."},
                            status=409,
                        )

                invoice_number = generate_unique_invoice_number()
     
                created_at_str = request.POST.get("created_at")
                created_at = parse_datetime(created_at_str) if created_at_str else timezone.now()
     
                if created_at and timezone.is_naive(created_at):
                    created_at = timezone.make_aware(created_at)
     
                total_amount = Decimal(request.POST.get("total_amount") or 0)
                paid_amount = Decimal(request.POST.get("paid_amount") or 0)
     
                reference_number = request.POST.get("reference_number")  # new field
                payment_mode = request.POST.get("payment_mode")  # new field

                invoice = Invoice.objects.create(
                    invoice_number=invoice_number,
                    invoice_type=request.POST.get("invoice_type"),
                    project_id=request.POST.get("project") or None,
                    lead_id=request.POST.get("lead"),
                    assigned_to_id=request.POST.get("employee") if hasattr(Invoice, "assigned_to") else None,
                    client_name=request.POST.get("client_name"),
                    client_email=request.POST.get("client_email"),
                    client_phone=request.POST.get("client_phone"),
                    total_amount=total_amount,
                    paid_amount=paid_amount,
                    branch=request.POST.get("branch"),
                    payment_status="Paid" if total_amount <= paid_amount and total_amount > 0 else ("Partly Paid" if paid_amount > 0 else "Not Paid"),
                    created_at=created_at,
                    reference_number=reference_number if hasattr(Invoice, "reference_number") else None,
                    client_educational_details=request.POST.get("client_educational_details"),
                    payment_mode=payment_mode if hasattr(Invoice, "payment_mode") else None,
                )
                # Create initial payment history entry
                if paid_amount > 0:
                    InvoicePayment.objects.create(
                        invoice=invoice,
                        amount=paid_amount,
                        payment_mode=payment_mode,
                        reference_number=reference_number,
                        created_by=request.user
                    )
                                
                lead_id = request.POST.get("lead")
                if request.user.role.lower() == "admin":
                    lead = Lead.objects.filter(id=lead_id).first()
                else:
                    lead = Lead.objects.filter(id=lead_id, created_by=request.user).first()
                
                # Basic security: If telecaller tries to link an invoice to a lead they don't own
                if not lead and lead_id:
                     return HttpResponse("Error: Unauthorized lead access", status=403)
    
            if lead and lead.lead_type in ["student", "graduate"]:
                tab = lead.lead_type
            else:
                tab = "client"

            clear_invoice_cache(request.user.id)
            return redirect(f"{reverse('invoices')}?tab={tab}&status=all&success=added")
        except Exception as e:
            return HttpResponse(f"Error: {e}")  
 
    return redirect("invoices")  

@login_required
def edit_invoice(request, id):
    if request.user.role.lower() == "admin":
        invoice = get_object_or_404(Invoice, id=id)
    else:
        # Check ownership through the lead
        invoice = get_object_or_404(Invoice, id=id, lead__created_by=request.user)

    if request.method == "POST":
        invoice.client_name = request.POST.get("client_name")
        invoice.client_email = request.POST.get("client_email")
        invoice.client_phone = request.POST.get("client_phone")
        invoice.total_amount = Decimal(request.POST.get("total_amount") or 0)

        new_paid_amount = Decimal(request.POST.get("new_payment_amount") or 0)

        if new_paid_amount > 0:
            InvoicePayment.objects.create(
                invoice=invoice,
                amount=new_paid_amount,
                payment_mode=request.POST.get("payment_mode"),
                reference_number=request.POST.get("reference_number"),
                created_by=request.user
            )

        total_paid = invoice.payments.aggregate(
            total=models.Sum("amount")
        )["total"] or Decimal("0.00")

        invoice.paid_amount = total_paid
        invoice.pending_amount = invoice.total_amount - total_paid

        if invoice.pending_amount <= 0:
            invoice.payment_status = "Paid"
        elif total_paid > 0:
            invoice.payment_status = "Partly Paid"
        else:
            invoice.payment_status = "Not Paid"


        employee_id = request.POST.get("employee")

        if employee_id:   
            invoice.assigned_to = Employee.objects.filter(id=int(employee_id)).first()
        else:
            invoice.assigned_to = None  
        branch = request.POST.get("branch")
        if branch is not None:
            invoice.branch = branch
        
        invoice.save()

        clear_invoice_cache(request.user.id)

        lead_type = invoice.lead.lead_type

        if lead_type in ["student", "graduate"]:
            tab = lead_type
        else:
            tab = "client"

        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({
                "success": True,
                "id": invoice.id,
                "paid": f"{invoice.paid_amount:.2f}",
                "pending": f"{invoice.pending_amount:.2f}",
                "status": invoice.payment_status,
            })

        return redirect(f"{reverse('invoices')}?tab={tab}&status=all")

    # ✅ CRITICAL FIX — HANDLE GET REQUEST
    return redirect("invoices")
        

 
@require_POST
@login_required
def delete_invoice(request, invoice_id):
    # Restrict deletion to admin or owner
    if request.user.role.lower() == "admin":
        invoice = get_object_or_404(Invoice, id=invoice_id)
    else:
        invoice = get_object_or_404(Invoice, id=invoice_id, lead__created_by=request.user)
        # Even if owner, check if telecallers are allowed to delete (lead deletion is restricted)
        # Based on delete_lead, telecallers might not be allowed. 
        # But I'll stick to ownership for now unless I see a role block.
        # Actually, let's match delete_lead's role check if appropriate.
        if request.user.role.lower() != "admin":
             return JsonResponse({"success": False, "error": "Permission denied"}, status=403)
 
    lead_type = invoice.lead.lead_type
    invoice.delete()

    clear_invoice_cache(request.user.id)
    messages.success(request, "Invoice deleted successfully.")
 
    base_url = reverse("invoices")
 
    tab = "client"
    if lead_type in ["student", "graduate"]:
        tab = lead_type
 
    return redirect(f"{base_url}?tab={tab}&status=all")

 


@login_required
def invoice_pdf(request, id):
    if request.user.role.lower() == "admin":
        invoice_qs = Invoice.objects.all()
    else:
        invoice_qs = Invoice.objects.filter(lead__created_by=request.user)

    invoice = get_object_or_404(
        invoice_qs.select_related("lead", "project").prefetch_related("payments"),
        id=id
    )

    def truncate(text, max_len=35):
        return (text[:max_len] + "...") if text and len(text) > max_len else text
 
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="Invoice_{invoice.invoice_number}.pdf"'
    )
 
    pdf = canvas.Canvas(response, pagesize=A4)
    width, height = A4
 
    # ==========================================================
    # LETTERHEAD BACKGROUND (NO CENTER LOGO)
    # ==========================================================
    bg_path = "payroll/static/img/letterheadbg.png"   # <- your cleaned letterhead
    if os.path.exists(bg_path):
        pdf.drawImage(
            ImageReader(bg_path),
            0, 0,
            width=width,
            height=height,
            preserveAspectRatio=True
        )
 
    # ----------------------------------------------------------
    # BASIC LAYOUT CONSTANTS
    # ----------------------------------------------------------
    left_margin = 20 * mm
    right_margin = width - 20 * mm
    line_gap = 7 * mm
 
    # start content a bit below top header
    y = height - 50 * mm
    # ==========================================================
    # ==========================================================
    # INVOICE TITLE BOX (HIGHLIGHTED)
    # ==========================================================
    box_height = 12 * mm
    box_padding = 4 * mm

    # full width box (nice look)
    pdf.setFillColor(colors.HexColor("#4A7EBB"))  # blue background
    pdf.rect(left_margin, y - box_height, right_margin - left_margin, box_height, stroke=0, fill=1)

    # optional border (clean)
    pdf.setStrokeColor(colors.HexColor("#3A6EA5"))
    pdf.rect(left_margin, y - box_height, right_margin - left_margin, box_height, stroke=1, fill=0)

    # INVOICE text
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 16)

    pdf.drawCentredString(
        width / 2,
        y - box_height + box_padding,
        "INVOICE"
    )

    # move cursor down
    y -= (box_height + 12 * mm)


 
    # ==========================================================
    # HELPER: DRAW ROW WITH 2 FIELDS (SIDE BY SIDE)
    # ==========================================================
    col1_x = left_margin
    col2_x = left_margin + 80 * mm
 
    def draw_double_row(label1, value1, label2, value2, y_pos):
        # left field (always)
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(col1_x, y_pos, f"{label1}:")
        pdf.setFont("Helvetica", 10)
        pdf.drawString(col1_x + 32 * mm, y_pos, value1 or "-")

        # right field (ONLY if label exists)
        if label2:
            pdf.setFont("Helvetica-Bold", 10)
            pdf.drawString(col2_x, y_pos, f"{label2}:")
            pdf.setFont("Helvetica", 10)
            pdf.drawString(col2_x + 32 * mm, y_pos, value2 or "-")

    # ==========================================================
    # INVOICE META INFO (SINGLE LINE ABOVE TABLE)
    # ==========================================================
    pdf.setFont("Helvetica-Bold", 10)
    pdf.setFillColor(colors.black)
    payment_mode = getattr(invoice, "payment_mode", "") or "NA"

    meta_y = y  # current y before table
    lead = invoice.lead
    # ---------------- ROW 1: Invoice No + Invoice Date ----------------

    # Invoice No
    pdf.drawString(left_margin, meta_y, f"Invoice No: {invoice.invoice_number}")

    # Invoice Date
    pdf.drawRightString(right_margin, meta_y, f"Invoice Date: {invoice.created_at.strftime('%d-%m-%Y')}")

    y -= (line_gap + 3 * mm)
    # ==========================================================
    # CUSTOMER DETAILS BLOCK (VERTICAL BLOCK, FIELDS 2-COL)
    # ==========================================================
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawCentredString(width / 2, y, "CUSTOMER DETAILS")
    y -= 4 * mm
    pdf.line(left_margin, y - 2, left_margin + 170 * mm, y - 2)
    y -= line_gap
  
    name = invoice.client_name or "-"
    email = invoice.client_email or "-"
    phone = invoice.client_phone or "-"
    city = lead.city if lead and lead.city else "-"
    
 
    # row 1: Name / Email
    draw_double_row("Name", truncate(name), "Email", truncate(email, 30), y)
    y -= line_gap
 
    # row 2: Phone / 
    proj_name = invoice.project.project_name if invoice.project else "-"
    draw_double_row("Phone", phone, "Project", truncate(proj_name), y)
 
    y -= (line_gap + 3 * mm)
   

 
    # ==========================================================
    # PAYMENT DETAILS BLOCK (BELOW CUSTOMER, 2-COL FIELDS)
    # ==========================================================
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawCentredString(width/2, y, "PAYMENT DETAILS")
    y -= 4 * mm
    pdf.line(left_margin, y - 2, left_margin + 170 * mm, y - 2)
    y -= 2 * mm
    payment_status = invoice.payment_status or "-"

    # ================ 3 ROWS, ONE BELOW ANOTHER ================
    def draw_single_row(label, value, y_pos):
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(left_margin, y_pos, f"{label}:")
        pdf.setFont("Helvetica", 10)
        pdf.drawString(left_margin + 35 * mm, y_pos, value)

    # space before table
    y -= 6 * mm

    # ==========================================================
    # INVOICE ITEMS TABLE (MAIN)
    # ==========================================================

    table_top = y

    # column positions (balanced spacing)
    c0 = left_margin
    c1 = c0 + 95 * mm   # DESCRIPTION
    c2 = c1 + 35 * mm   # STATUS
    c3 = right_margin   # AMOUNT

    # ---------------- HEADER ----------------
    pdf.setFillColor(colors.HexColor("#4A7EBB"))
    pdf.rect(c0, table_top - 8 * mm, c3 - c0, 8 * mm, stroke=0, fill=1)

    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 10)

    pdf.drawString(c0 + 4, table_top - 6 * mm, "DESCRIPTION")
    pdf.drawString(c1 + 4, table_top - 6 * mm, "STATUS")
    pdf.drawRightString(c3 - 6, table_top - 6 * mm, "AMOUNT")

    # ---------------- ROW ----------------
    row_y = table_top - 8 * mm - 8 * mm

    pdf.setFont("Helvetica", 10)
    pdf.setFillColor(colors.black)

    description = (
        lead.client_course_interested
        if lead and lead.client_course_interested
        else invoice.invoice_type
    )

    pdf.drawString(c0 + 4, row_y, description)
    pdf.drawString(c1 + 4, row_y, payment_status)
    pdf.drawRightString(c3 - 6, row_y, f"{invoice.total_amount:.2f}")

    # subtle separator line (optional but nice)
    pdf.setStrokeColor(colors.lightgrey)
    pdf.line(c0, row_y - 2, c3, row_y - 2)

    # move cursor
    y = row_y - 10 * mm


    # ==========================================================
    # PAYMENT HISTORY TABLE
    # ==========================================================
    payments = invoice.payments.all().order_by("-transaction_time")[:15]

    if payments.exists():
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(left_margin, y, "Payment History")
        y -= 6 * mm

        hist_header_height = 8 * mm
        hist_row_height = 9 * mm

        h0 = left_margin
        h1 = h0 + 35 * mm   # date
        h2 = h1 + 40 * mm   # mode
        h3 = h2 + 45 * mm   # reference
        h4 = right_margin  # amount

        hist_cols = [h0, h1, h2, h3, h4]

        table_height = hist_header_height + (len(payments) * hist_row_height)
        table_bottom = y - table_height

        # outer border
        pdf.rect(h0, table_bottom, h4 - h0, table_height, stroke=1, fill=0)

        # header bg
        pdf.setFillColor(colors.HexColor("#4A7EBB"))
        pdf.rect(h0, y - hist_header_height, h4 - h0, hist_header_height, stroke=0, fill=1)
        pdf.setFillColor(colors.white)
        pdf.setFont("Helvetica-Bold", 9)

        # vertical lines
        for x in hist_cols:
            pdf.line(x, table_bottom, x, y)

        # horizontal lines
        pdf.line(h0, y, h4, y)
        pdf.line(h0, y - hist_header_height, h4, y - hist_header_height)

        pdf.drawString(h0 + 3, y - hist_header_height + 2, "DATE")
        pdf.drawString(h1 + 3, y - hist_header_height + 2, "MODE")
        pdf.drawString(h2 + 3, y - hist_header_height + 2, "REFERENCE")
        pdf.drawString(h3 + 3, y - hist_header_height + 2, "AMOUNT")
        
        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica", 9)

        # rows
        row_y = y - hist_header_height - hist_row_height + 2
        pdf.setFont("Helvetica", 9)

        for pay in payments:
            pdf.drawString(h0 + 3, row_y, pay.transaction_time.strftime("%d-%m-%Y"))
            pdf.drawString(h1 + 3, row_y, pay.payment_mode or "-")
            pdf.drawString(h2 + 3, row_y, truncate(pay.reference_number or "-", 25))
            pdf.drawRightString(h4 - 6, row_y, f"{pay.amount:.2f}")

            pdf.line(h0, row_y - 2, h4, row_y - 2)  # row separator
            row_y -= hist_row_height

        y = table_bottom - 10 * mm


    # ==========================================================
    # SUMMARY TOTALS
    # ==========================================================
    pdf.setFont("Helvetica-Bold", 10)
    pdf.setFillColor(colors.black)

    pdf.drawRightString(c3 - 40 * mm, y, "Total Amount:")
    pdf.drawRightString(c3 - 6, y, f"{invoice.total_amount:.2f}")

    y -= line_gap
    pdf.drawRightString(c3 - 40 * mm, y, "Paid Amount:")
    pdf.drawRightString(c3 - 6, y, f"{invoice.paid_amount:.2f}")

    y -= line_gap
    pdf.setFillColor(colors.HexColor("#B91C1C"))
    pdf.drawRightString(c3 - 40 * mm, y, "Pending Amount:")
    pdf.drawRightString(c3 - 6, y, f"{invoice.pending_amount:.2f}")
 
 
    pdf.showPage()
    pdf.save()
    return response 
 
 
@login_required
def client_details(request, lead_id):
    if request.user.role.lower() == "admin":
        lead = get_object_or_404(Lead, id=lead_id)
    else:
        lead = get_object_or_404(Lead, id=lead_id, created_by=request.user)
 
    return render(request, "clientdetails.html", {
        "lead": lead
    })



def exam_results_table(request):
    if not request.user.is_authenticated:
        return redirect("login")  
   
    results = get_exam_results()  # latest first
    results = sorted(results,
        key=lambda r: r.get("id", 0),   # change field if needed
        reverse=True
    )
    lang = request.GET.get("lang")
    status = request.GET.get("status")
    #language filter
    if lang:
        if lang == "Others":
            results = [
                r for r in results
                if r.get("languageName") not in ["Python", "Java", "React"]
            ]
        else:
            results = [
                r for r in results
                if r.get("languageName") == lang
            ]
    #status filter
    if status:
        results = [
            r for r in results
            if r.get("status") == status
        ]


    context = {
        "results": results,
        "lang":lang,
        "status":status
    }
    return render(request, "exam_results.html", context)