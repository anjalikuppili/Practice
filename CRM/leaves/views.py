from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse
from django.db import transaction

from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib.auth import get_user_model
import json
from .models import Leave
from add_employee.models import Employee
from loginapp.models import Token
from django.contrib import messages
from datetime import date, timedelta
from add_employee.models import Holiday
from calendar import monthrange
from .utils import get_paid_leave_summary
from django.http import HttpResponseForbidden
from django.utils import timezone
from leaves.utils import apply_year_end_carry_forward,is_weekoff
from datetime import datetime, time
from leaves.models import LeaveBalance
from django.db.models import Sum, Q
from datetime import date
from calendar import monthrange
from django.utils import timezone
from datetime import time
from leaves.models import Leave
from django.conf import settings
from etimeoffice.context_processors import inout_punch_context
from decimal import Decimal
from django.db.models import Count
from django.core.paginator import Paginator
from django.core.cache import cache
from django.db.models import Count, Q, F, IntegerField, ExpressionWrapper
from django.contrib.auth.decorators import login_required
from django.template.response import TemplateResponse
from notifications.utils import notify_user 
from notifications.utils import resolve_notification_url
User = get_user_model()


def bump_leave_list_cache_version(*user_ids):
    impacted_user_ids = {
        user_id for user_id in user_ids if user_id
    }
    admin_ids = cache.get("admin_user_ids")

    if admin_ids is None:
        admin_ids = list(
            Employee.objects.filter(role="admin").values_list("id", flat=True)
        )
        cache.set("admin_user_ids", admin_ids, timeout=300)  # 5 min cache

    impacted_user_ids.update(admin_ids)

    for user_id in impacted_user_ids:
        version_key = f"leave_list_version_{user_id}"
        current_version = cache.get(version_key, 1)
        cache.set(version_key, current_version + 1, timeout=3600)
 
 

#  LEAVE LIST PAGE
@login_required
def applied_view(request):
    auth_token = request.session.get('auth_token', None)
    user = request.user
    allowed_statuses = {"all", "pending", "approved", "rejected"}
    status = (request.GET.get("status") or "all").strip().lower()
    if status not in allowed_statuses:
        status = "all"
    search = request.GET.get("search", "").strip()
    page_number = request.GET.get("page") or "1"
    is_ajax_request = (
        "X-Requested-With" in request.headers
        and request.headers["X-Requested-With"] == "XMLHttpRequest"
    )
    use_cache = request.method == "GET" and not is_ajax_request
    cache_key = None

    if use_cache:
        cache_version = cache.get(f"leave_list_version_{user.id}", 1)
        cache_key = f"leave_list:{user.id}:{status}:{page_number}:v{cache_version}"

    cached_response = None
    if use_cache:
        cached_response = cache.get(cache_key)
    if cached_response:
        return HttpResponse(cached_response, content_type="text/html")

    if user.role == "admin":
        leaves_queryset = Leave.objects.select_related("employee").filter(
            is_cancelled=False
        )
    else:
        leaves_queryset = Leave.objects.select_related("employee").filter(
            employee=user,
            is_cancelled=False
        )

    if search:
        # Step 1: Try precise search (FAST - index friendly)
        precise_qs = leaves_queryset.filter(
            employee__employee_code__iexact=search
        )

        if precise_qs.exists():
            leaves_queryset = precise_qs
        else:
            # Step 2: fallback to broad search (only if needed)
            leaves_queryset = leaves_queryset.filter(
                Q(employee__first_name__icontains=search) |
                Q(employee__last_name__icontains=search) |
                Q(department__icontains=search) |
                Q(leave_type__icontains=search)
            )

    counts = {
        "all": 0,
        "pending": 0,
        "approved": 0,
        "rejected": 0,
    }

    if status != "all":
        leaves_queryset = leaves_queryset.filter(status=status)

    leaves_queryset = leaves_queryset.order_by('-id')

    paginator = Paginator(leaves_queryset, 10)
    leaves = paginator.get_page(page_number)

    query_params = request.GET.copy()
    if status == "all" and "status" not in request.GET:
        query_params.pop("status", None)
    else:
        query_params["status"] = status
    if search:
        query_params["search"] = search
    else:
        query_params.pop("search", None)
    query_params.pop("page", None)
    filter_query = query_params.urlencode()
    extra_query_items = []

    for key, values in query_params.lists():
        if key == "search":
            continue

        for value in values:
            extra_query_items.append({
                "key": key,
                "value": value,
            })

    context = {
        'token': auth_token,
        'user': user,
        'leaves': leaves,
        'counts': counts,
        'status': status,
        'search': search,
        'filter_query': filter_query,
        'extra_query_items': extra_query_items,
    }

    if is_ajax_request:
        response = render(request, 'Leavedetails.html', context)
        response["X-Current-Page"] = str(leaves.number)
        response["X-Has-Previous"] = str(leaves.has_previous()).lower()
        response["X-Has-Next"] = str(leaves.has_next()).lower()

        if leaves.has_previous():
            response["X-Previous-Page"] = str(leaves.previous_page_number())

        if leaves.has_next():
            response["X-Next-Page"] = str(leaves.next_page_number())

        return response

    response = render(request, 'Leavedetails.html', context)
    if use_cache:
        cache.set(cache_key, response.content, timeout=10)
    return response


def notify_leave_user(user, title, message, leave_id):
    notify_user(
        user=user,
        message=message,
        title=title,
        category="leave",
        object_id=leave_id,
        url=resolve_notification_url(category="leave", user=user),
        push_data={"leave_id": str(leave_id)},
    )

 
@login_required
@require_POST
def process_leave(request, leave_id):
    try:
        data = json.loads(request.body or "{}")
        action = (data.get("action") or "").strip()

        if not action:
            return JsonResponse({"error": "Action is required"}, status=400)

        with transaction.atomic():
            # 1. Fetch with row lock
            try:
                leave = Leave.objects.select_for_update().get(id=leave_id)
            except Leave.DoesNotExist:
                return JsonResponse({"error": "Leave not found"}, status=404)

            # 2. ALL checks inside transaction
            if leave.is_cancelled:
                return JsonResponse({
                    "status": "ignored",
                    "msg": "Leave has been cancelled"
                })

            if leave.status != "pending":
                return JsonResponse({
                    "status": "ignored",
                    "msg": "Already processed"
                })

            # 3. Action logic
            if action == "APPROVE":
                leave.admin_permission = "Admin Approved"
                leave.status = "approved"
                leave.save(update_fields=["admin_permission", "status"])

                if leave.start_date == leave.end_date:
                    date_str = leave.start_date.strftime("%b %d")
                else:
                    date_str = f"{leave.start_date.strftime('%b %d')}–{leave.end_date.strftime('%b %d')}"
                
                msg = f"Your leave for {date_str} was approved"


                print("NOTIFY CALLED", leave.id)
                notify_user(
                    user=leave.employee,
                    message=msg,
                    title="Leave Approved",
                    category="leave",
                    object_id=leave.id,
                )

                leave_status = "approved"

            elif action == "REJECT":
                leave.admin_permission = "Admin Rejected"
                leave.status = "rejected"
                leave.save(update_fields=["admin_permission", "status"])

                if leave.start_date == leave.end_date:
                    date_str = leave.start_date.strftime("%b %d")
                else:
                    date_str = f"{leave.start_date.strftime('%b %d')}–{leave.end_date.strftime('%b %d')}"
                
                msg = f"Your leave for {date_str} was rejected"


                print("NOTIFY CALLED", leave.id)
                notify_user(
                    user=leave.employee,
                    message=msg,
                    title="Leave Rejected",
                    category="leave",
                    object_id=leave.id,
                )

                leave_status = "rejected"

            else:
                return JsonResponse({"error": "Invalid action"}, status=400)

        # 4. Cache bump and success response
        bump_leave_list_cache_version(leave.employee_id, request.user.id)
        return JsonResponse({
            "status": "success",
            "leave_id": leave.id,
            "leave_status": leave_status
        })

    except Exception as e:
        print("ERROR:", e)
        return JsonResponse({"error": str(e)}, status=500)

    

#  ADD LEAVE (EMPLOYEE APPLY)
 
@login_required
def add_leave(request):
    if request.method == "POST":
        leave_type = request.POST.get("leave_type")
        start_date = request.POST.get("start_date")
        end_date = request.POST.get("end_date")
        reason = request.POST.get("reason")
        file_obj = request.FILES.get("upload_document")
        leave_mode = request.POST.get("leave_mode", "full")
        half_day_type = request.POST.get("half_day_type")
 
        # Parse dates
        try:
            start_date_obj = datetime.strptime(start_date, "%Y-%m-%d").date()
            end_date_obj = datetime.strptime(end_date, "%Y-%m-%d").date()
        except ValueError:
            messages.error(request, "Invalid date format.")
            return redirect("apply_leave")
        if leave_mode == "half":
            if start_date_obj != end_date_obj:
                messages.error(request, "Half-day leave must be for a single date.")
                return redirect("apply_leave")
 
            if is_weekoff(start_date_obj) or is_holiday(start_date_obj):
                messages.error(
                    request,
                    "Half-day leave cannot be applied on holiday or week-off."
                )
                return redirect("apply_leave")
 
        with transaction.atomic():
            Employee.objects.select_for_update().get(pk=request.user.pk)

            # Overlap Check: any pending/approved leave blocks the requested date range.
            overlapping_exists = Leave.objects.filter(
                employee=request.user,
                is_cancelled=False,
                status__in=["pending", "approved"],
                start_date__lte=end_date_obj,
                end_date__gte=start_date_obj,
            )

            if overlapping_exists.exists():
                messages.error(
                    request,
                    "You already have a leave request in this date range."
                )
                return redirect("apply_leave")

            # --------------------------------------------------------------------
            calculated_days = calculate_leave_days_for_range(
                start_date_obj,
                end_date_obj,
                leave_mode
            )

            if calculated_days <= 0:
                messages.error(request, "Selected dates contain no working days.")
                return redirect("apply_leave")

            leave = Leave.objects.create(
                employee=request.user,
                department=request.user.department,
                designation=request.user.designation,
                leave_type=leave_type,
                start_date=start_date_obj,
                end_date=end_date_obj,
                reason=reason,
                attachment=file_obj,
                status="pending",
                leave_mode=leave_mode,
                half_day_type=half_day_type if leave_mode == "half" else None,
                calculated_days=calculated_days,
            )
        bump_leave_list_cache_version(request.user.id)
 

        # Notify ALL Admins
        admins = Employee.objects.filter(role="admin")
 
        if admins.exists():
            if leave.start_date == leave.end_date:
                date_str = leave.start_date.strftime("%b %d")
            else:
                date_str = f"{leave.start_date.strftime('%b %d')}–{leave.end_date.strftime('%b %d')}"
            
            admin_msg = f"{request.user.get_full_name()} applied for leave ({date_str})"


 
            for admin in admins:
                notify_user(
                    user=admin,
                    message=admin_msg,
                    title="New Leave Request",
                    category="leave",
                    object_id=leave.id,
                )
 
 
        # Notify Employee
        # Notify Employee (Bell only, no push)
        if leave.start_date == leave.end_date:
            date_str = leave.start_date.strftime("%b %d")
        else:
            date_str = f"{leave.start_date.strftime('%b %d')}–{leave.end_date.strftime('%b %d')}"
        
        pending_msg = f"Your leave for {date_str} is pending approval"



        notify_user(
            user=request.user,
            title="Leave Submitted",
            message=pending_msg,
            category="leave",
            object_id=leave.id,
            url=resolve_notification_url(category="leave", user=request.user),
            push_data={"leave_id": str(leave.id)},
            send_push=False
            )

 
        messages.success(request, "Leave request submitted successfully!")
        return redirect("apply_leave")
    summary = get_paid_leave_summary(request.user)
 
    return render(request, "add_leave.html", {
        "leave_summary": summary})


def _is_weekoff(day_obj):
    week_off_days = getattr(settings, "WEEK_OFF_DAYS", [6])
    return day_obj.weekday() in week_off_days

 
 
def is_holiday(day):
    return Holiday.objects.filter(
        start_date__lte=day,
        end_date__gte=day
    ).exists()
 
def calculate_leave_days_for_range(start_date, end_date, leave_mode):
    """
    Same rules as payroll, but for applying leave
    """
    if leave_mode == "half":
        return Decimal("0.5")

    holiday_ranges = Holiday.objects.filter(
        start_date__lte=end_date,
        end_date__gte=start_date
    ).values_list("start_date", "end_date")
    holidays = set()

    for holiday_start, holiday_end in holiday_ranges:
        current_holiday = max(holiday_start, start_date)
        last_holiday = min(holiday_end, end_date)

        while current_holiday <= last_holiday:
            holidays.add(current_holiday)
            current_holiday += timedelta(days=1)

    total = 0
    current = start_date

    while current <= end_date:
        if not is_weekoff(current) and current not in holidays:
            total += 1
        current += timedelta(days=1)

    return total
 
 
 
@login_required
@require_POST
def cancel_leave(request, leave_id):
    leave = get_object_or_404(Leave, id=leave_id)

    #  1. Ownership check
    if request.user != leave.employee:
        return JsonResponse({"error": "Unauthorized"}, status=403)

    #  2. Role restriction (IMPORTANT)
    allowed_roles = ["employee", "tele_caller", "trainee"]
    if request.user.role not in allowed_roles:
        return JsonResponse({
            "error": "Your role is not allowed to cancel leave"
        }, status=403)

    #  3. Only pending allowed
    if leave.status != "pending":
        return JsonResponse({
            "error": "Only pending leave can be cancelled"
        }, status=400)

    # 4. Time restriction (AFTER 8 AM BLOCK)
    now = timezone.localtime()
    today = now.date()

    if leave.start_date == today and now.time() >= time(8, 0):
        return JsonResponse({
            "error": "Cannot cancel leave after 8 AM on start date"
        }, status=400)

    #  5. HARD DELETE (keep your existing logic)
    leave_employee_id = leave.employee_id
    leave.delete()
    bump_leave_list_cache_version(leave_employee_id, request.user.id)

    return JsonResponse({
        "status": "success",
        "msg": "Leave request deleted successfully"
    }) 
 
@login_required
def year_end_leave_ui(request):
    user = request.user
 
    #  Role protection
    if user.role != "admin":
        return HttpResponseForbidden("Unauthorized access")
 
    current_year = timezone.now().year
    previous_year = current_year - 1
 
    results = []
 
    if request.method == "POST":
        action = request.POST.get("action")
 
        #  APPLY carry forward
        if action == "apply":
            now_ist = timezone.localtime()
 
            # Allow ONLY from Jan 1, 12:00 AM IST
            if not (
                now_ist.month == 1 and
                now_ist.day >= 1 and
                now_ist.time() >= time(0, 0)
            ):
                messages.error(
                    request,
                    "Carry-forward can be applied ONLY on or after January 1, 12:00 AM IST."
                )
                return redirect("year_end_carry_forward")
 
            #  Prevent double execution
            if LeaveBalance.objects.filter(year=current_year).exists():
                messages.warning(
                    request,
                    "Carry-forward already applied for this year."
                )
                return redirect("year_end_carry_forward")
 
            for emp in Employee.objects.all():
                result = apply_year_end_carry_forward(emp, previous_year)
                results.append(result)
 
            messages.success(
                request,
                f"Carry-forward successfully applied for {previous_year}."
            )
 
        #  REVERT carry forward
        elif action == "revert":
            deleted_count, _ = LeaveBalance.objects.filter(
                year=current_year
            ).delete()
 
            messages.warning(
                request,
                f"Carry-forward reverted successfully. "
                f"({deleted_count} records removed)"
            )
    already_applied = LeaveBalance.objects.filter(
    year=current_year
)   .exists()
 
    return render(request, "year_end_carry_forward.html", {
        "previous_year": previous_year,
        "current_year": current_year,
        "results": results,
        "already_applied": already_applied,
    })
 
from django.http import HttpResponseForbidden
from django.db.models import Sum, Q
from datetime import date
from calendar import monthrange
 
 
 
def auto_cancel_pending_leaves():
    """
    Same as pressing Cancel button, but automatic
    """
    now = timezone.localtime()
    today = now.date()
 
    if now.time() < time(8, 0):
        return "Not 8 AM yet"
 
    leaves = Leave.objects.filter(
        status="pending",
        start_date=today
    )
 
    count = leaves.count()
    leaves.delete()  
 
    return f"Auto-cancelled {count} leaves"


from django.shortcuts import render
from django.http import JsonResponse
from django.core.cache import cache
from datetime import datetime
from add_employee.models import Employee
from etimeoffice.context_processors import inout_punch_context


def show_leave_summary(request):
    employees = Employee.objects.all()
    return render(request, "leave_summary.html", {"employees": employees})


def get_filtered_attendance(request):
    emp_code = request.GET.get("employee_code", "ALL")
    from_date_str = request.GET.get("from_date")
    to_date_str = request.GET.get("to_date")
    search_query = request.GET.get("search", "").lower()
    page_number = request.GET.get("page", 1)

    try:
        from_date = datetime.strptime(from_date_str, "%Y-%m-%d").date()
        to_date = datetime.strptime(to_date_str, "%Y-%m-%d").date()
    except Exception:
        return JsonResponse({"error": "Invalid date range"}, status=400)

    # Fetch API data through context processor
    api_data = inout_punch_context(request, emp_code=emp_code, from_date=from_date, to_date=to_date)
    all_records = api_data.get("InOutPunchData", [])

    # Filter records
    filtered = []
    for rec in all_records:
        row = {
            "Empcode": rec.get("Empcode"),
            "Name": rec.get("Name"),
            "DateString": rec.get("DateString"),
            "INTime": rec.get("INTime"),
            "OUTTime": rec.get("OUTTime"),
            "WorkTime": rec.get("WorkTime"),
            "Status": rec.get("Status"),
            "Remark": rec.get("Remark"),
        }

        # Search Filter
        if search_query:
            if not any(search_query in str(v).lower() for v in row.values()):
                continue

        filtered.append(row)

    # Pagination (31 is best for monthly view)
    paginator = Paginator(filtered, 31)
    page_obj = paginator.get_page(page_number)

    # Summary calculation (ONLY current page data is wrong, so use full filtered list)
    total_working = present_days = half_days = leaves = week_off = 0

    for rec in filtered:
        status = (rec.get("Status") or "").strip().upper()

        if status in ["P", "P/2", "A", "WO"]:
            total_working += 1

        if status == "P":
            present_days += 1
        elif status == "P/2":
            half_days += 1
        elif status == "A":
            leaves += 1
        elif status == "WO":
            week_off += 1

    paid_days = present_days + (half_days * 0.5)
    lap_days = total_working - paid_days

    summary = {
        "total_working": total_working,
        "present_days": present_days,
        "half_days": half_days,
        "leaves": leaves,
        "week_off": week_off,
        "paid_days": round(paid_days, 2),
        "lap_days": round(lap_days, 2),
    }

    return JsonResponse({
        "attendance_data": list(page_obj),
        "page": page_obj.number,
        "has_next": page_obj.has_next(),
        "has_previous": page_obj.has_previous(),
        "summary": summary
    })


@login_required
def leave_summary_view(request):
    user = request.user

    #  Step 1 — Base queryset (CLEAN, no annotate)
    base_qs = Leave.objects.filter(employee=user)

    #  Step 2 — Status counts (uses base_qs)
    status_counts = base_qs.aggregate(
        approved=Count('id', filter=Q(status='approved')),
        rejected=Count('id', filter=Q(status='rejected')),
        pending=Count('id', filter=Q(status='pending')),
    )

    # Step 3 — Leave type counts (uses base_qs)
    leave_counts = base_qs.values('leave_type').annotate(count=Count('id'))

    leave_counts_dict = {
        'Sick': 0,
        'Casual': 0,
        'Annual': 0,
        'Maternity': 0,
        'Paternity': 0,
        'Unpaid': 0,
        'Study': 0,
        'Other': 0
    }

    for lc in leave_counts:
        leave_type = lc['leave_type'].capitalize()
        if leave_type in leave_counts_dict:
            leave_counts_dict[leave_type] = lc['count']

    #  Step 4 — Optimized queryset ONLY for display
    leaves = base_qs.only(
        'id',
        'leave_type',
        'start_date',
        'end_date',
        'status'
    ).annotate(
        _total_days=ExpressionWrapper(
            F('end_date') - F('start_date') + 1,
            output_field=IntegerField()
        )
    )

    context = {
        'leaves': leaves,
        'leave_counts': leave_counts_dict,
        'approved': status_counts['approved'],
        'rejected': status_counts['rejected'],
        'pending': status_counts['pending'],
    }

    return TemplateResponse(request, "leave_summar.html", context)
