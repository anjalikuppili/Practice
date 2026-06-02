import json
import logging
import random
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.timezone import localtime
from django.views.decorators.http import require_POST

from add_employee.models import Employee
from notifications.utils import notify_user, resolve_notification_url

from .models import Ticket

User = get_user_model()
logger = logging.getLogger(__name__)

TICKET_SUBMISSION_SESSION_KEY = "support_ticket_submission_tokens"
TICKET_USED_SESSION_KEY = "support_ticket_used_tokens"
TICKET_IDEMPOTENCY_CACHE_TTL = 60 * 60 * 24
TICKET_TOKEN_HISTORY_LIMIT = 20


def _normalize_ticket_tokens(tokens):
    if not isinstance(tokens, list):
        return []
    return [token for token in tokens if isinstance(token, str)][-TICKET_TOKEN_HISTORY_LIMIT:]


def _ensure_session_key(request):
    if not request.session.session_key:
        request.session.create()
    return request.session.session_key


def _issue_ticket_submission_token(request):
    _ensure_session_key(request)
    token = uuid.uuid4().hex
    pending_tokens = _normalize_ticket_tokens(
        request.session.get(TICKET_SUBMISSION_SESSION_KEY, [])
    )
    pending_tokens.append(token)
    request.session[TICKET_SUBMISSION_SESSION_KEY] = pending_tokens[-TICKET_TOKEN_HISTORY_LIMIT:]
    request.session.modified = True
    return token


def _mark_ticket_submission_used(request, token):
    pending_tokens = [
        value
        for value in _normalize_ticket_tokens(
            request.session.get(TICKET_SUBMISSION_SESSION_KEY, [])
        )
        if value != token
    ]
    used_tokens = _normalize_ticket_tokens(
        request.session.get(TICKET_USED_SESSION_KEY, [])
    )
    used_tokens.append(token)
    request.session[TICKET_SUBMISSION_SESSION_KEY] = pending_tokens[-TICKET_TOKEN_HISTORY_LIMIT:]
    request.session[TICKET_USED_SESSION_KEY] = used_tokens[-TICKET_TOKEN_HISTORY_LIMIT:]
    request.session.modified = True


def _ticket_idempotency_cache_key(request, token):
    session_key = _ensure_session_key(request)
    return f"support_ticket:create:{session_key}:{token}"


def _notify_ticket_assignment(assigned_user, ticket):
    try:
        notify_user(
            user=assigned_user,
            title="New Support Ticket Assigned",
            message=f"Ticket '{ticket.subject}' has been assigned to you.",
            category="ticket",
            object_id=ticket.id,
            url=resolve_notification_url(category="ticket", user=assigned_user),
            data={
                "ticket_id": str(ticket.id),
                "type": "ticket_assigned",
            },
        )
    except Exception:
        logger.exception("Failed to send ticket assignment notification for ticket %s", ticket.id)


# LIST VIEW
@login_required
def ticket_list(request):
    user = request.user

    if user.role in ["manager", "admin"]:
        tickets = Ticket.objects.all().order_by("-date_created")
    else:
        full_name = user.get_full_name().strip()

        tickets = Ticket.objects.filter(
            Q(created_by_email=user.email) |
            Q(assigned_to__iexact=full_name)
        ).order_by("-date_created")

    return render(request, "list.html", {"tickets": tickets})


# CREATE TICKET
@login_required
def create_ticket(request):
    employees = Employee.objects.filter(is_active=True).values(
        "id", "first_name", "last_name", "email", "department"
    )

    if request.method == "POST":
        submission_token = request.POST.get("submission_token", "").strip()
        pending_tokens = _normalize_ticket_tokens(
            request.session.get(TICKET_SUBMISSION_SESSION_KEY, [])
        )
        used_tokens = _normalize_ticket_tokens(
            request.session.get(TICKET_USED_SESSION_KEY, [])
        )

        if (
            not submission_token
            or submission_token in used_tokens
            or submission_token not in pending_tokens
        ):
            return redirect("ticket_list")

        idempotency_key = _ticket_idempotency_cache_key(request, submission_token)
        if not cache.add(idempotency_key, "used", timeout=TICKET_IDEMPOTENCY_CACHE_TTL):
            return redirect("ticket_list")

        ticket_id = f"TKT-{random.randint(10000, 99999)}"
        user = request.user
        assigned_employee = Employee.objects.filter(
            id=request.POST.get("assigned_to")
        ).first()
        assigned_user = None

        try:
            with transaction.atomic():
                ticket = Ticket.objects.create(
                    subject=request.POST.get("subject", ticket_id),
                    category=request.POST.get("category"),
                    details=request.POST.get("details"),
                    priority=request.POST.get("priority"),
                    department=request.POST.get("department") or
                               (assigned_employee.department if assigned_employee else ""),
                    location=request.POST.get("location"),
                    assigned_to=(
                        f"{assigned_employee.first_name} {assigned_employee.last_name}"
                        if assigned_employee else ""
                    ),
                    created_by_name=user.get_full_name() or user.username,
                    created_by_email=user.email,
                    created_by_phone=getattr(user, "mobile_number", ""),
                    date_created=timezone.now(),
                )

                if "documents" in request.FILES:
                    ticket.documents = request.FILES["documents"]
                    ticket.save(update_fields=["documents"])

                if assigned_employee:
                    assigned_user = User.objects.filter(email=assigned_employee.email).first()

                if assigned_user:
                    transaction.on_commit(
                        lambda assigned_user=assigned_user, ticket=ticket: _notify_ticket_assignment(
                            assigned_user,
                            ticket,
                        )
                    )
        except Exception:
            cache.delete(idempotency_key)
            raise

        _mark_ticket_submission_used(request, submission_token)
        return redirect("ticket_list")

    submission_token = _issue_ticket_submission_token(request)
    return render(
        request,
        "create.html",
        {
            "employees": employees,
            "submission_token": submission_token,
        },
    )


# SUMMARY (MODAL DATA)
@login_required
def ticket_summary(request, ticket_id):
    ticket = get_object_or_404(Ticket, id=ticket_id)
    user = request.user

    if user.role not in ["manager", "admin"]:
        is_creator = ticket.created_by_email == user.email
        is_assigned = ticket.assigned_to.lower() == user.get_full_name().lower()

        if not (is_creator or is_assigned):
            return JsonResponse({"error": "Not allowed"}, status=403)

    def fmt(dt):
        return localtime(dt).strftime("%b %d, %Y %I:%M %p") if dt else ""

    return JsonResponse({
        "id": ticket.id,
        "subject": ticket.subject,
        "category": ticket.category,
        "category_display": ticket.get_category_display(),
        "details": ticket.details,
        "created_by_name": ticket.created_by_name,
        "created_by_email": ticket.created_by_email,
        "created_by_phone": ticket.created_by_phone,
        "priority": ticket.priority,
        "status": ticket.status,
        "date_created": fmt(ticket.date_created),
        "last_updated": fmt(ticket.last_updated),
        "documents_url": ticket.documents.url if ticket.documents else None,
        "assigned_to": ticket.assigned_to,
        "department": ticket.department,
        "location": ticket.location,
    })


# STATUS UPDATE
@login_required
@require_POST
def update_ticket_status(request, ticket_id):
    ticket = get_object_or_404(Ticket, id=ticket_id)
    user = request.user

    # ONLY admin/manager OR assigned employee
    if user.role not in ["manager", "admin"]:

        is_assigned = (
            ticket.assigned_to and
            ticket.assigned_to.strip().lower() ==
            user.get_full_name().strip().lower()
        )

        if not is_assigned:
            return JsonResponse({"error": "Not allowed"}, status=403)

    try:
        payload = json.loads(request.body)
        new_status = payload.get("status", "").strip().lower()
    except Exception:
        return HttpResponseBadRequest("Invalid JSON")

    valid_statuses = dict(Ticket.STATUS_CHOICES)
    if new_status not in valid_statuses:
        return HttpResponseBadRequest("Invalid status")

    ticket.status = new_status
    ticket.last_updated = timezone.now()
    ticket.save(update_fields=["status", "last_updated"])

    return JsonResponse({
        "success": True,
        "status": valid_statuses[new_status],
        "value": new_status,
    })


@login_required
@require_POST
def update_ticket_assignment(request, ticket_id):
    ticket = get_object_or_404(Ticket, id=ticket_id)
    user = request.user

    if user.role not in ["manager", "admin"]:
        return JsonResponse({"error": "Not allowed"}, status=403)

    old_assigned = ticket.assigned_to
    new_assigned_id = request.POST.get("assigned_to")
    assigned_employee = Employee.objects.filter(id=new_assigned_id).first()

    new_assigned = (
        f"{assigned_employee.first_name} {assigned_employee.last_name}"
        if assigned_employee else ""
    )

    ticket.assigned_to = new_assigned
    ticket.last_updated = timezone.now()
    ticket.save(update_fields=["assigned_to", "last_updated"])

    if old_assigned != new_assigned and assigned_employee:
        assigned_user = User.objects.filter(email=assigned_employee.email).first()

        if assigned_user:
            notify_user(
                user=assigned_user,
                title="Support Ticket Assigned",
                message=f"You have been assigned ticket '{ticket.subject}'.",
                category="ticket",
                object_id=ticket.id,
                url=resolve_notification_url(category="ticket", user=assigned_user),
                data={
                    "ticket_id": str(ticket.id),
                    "type": "ticket_reassigned"
                }
            )

    return JsonResponse({"success": True})


@login_required
def ticket_detail(request, ticket_id):
    ticket = get_object_or_404(Ticket, id=ticket_id)
    user = request.user

    if user.role not in ["manager", "admin"]:
        is_creator = ticket.created_by_email == user.email
        is_assigned = ticket.assigned_to.lower() == user.get_full_name().lower()

        if not (is_creator or is_assigned):
            return JsonResponse({"error": "Not allowed"}, status=403)

    return render(request, "ticket_detail.html", {"ticket": ticket})
