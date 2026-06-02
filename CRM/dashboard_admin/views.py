
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.db.models import (
    Count, Sum, Max, Q, F,
    ExpressionWrapper, DurationField,
)
from urllib.parse import urlencode as url_encode
from datetime import datetime, timedelta
from django.db.models.functions import Coalesce
from add_employee.models import Employee
from loginapp.models import Token
from dashboard_base.models import UserLoginHistory
from core.decorators import admin_required


# ════════════════════════════════════════════════════════════
#  CONSTANTS
# ════════════════════════════════════════════════════════════

# Only these role values are accepted in the ?role= param
VALID_ROLES = {'admin', 'manager', 'employee'}

# Only these status values are accepted in the ?status= param
VALID_STATUSES = {'active', 'offline', ''}

# Map of ?sort= param values to ORM field names
VALID_SORTS = {
    'name':    'first_name',
    '-name':   '-first_name',
    'logins':  'total_logins',
    '-logins': '-total_logins',
    'idle':    'idle_logouts',
    '-idle':   '-idle_logouts',
    'hours':   'total_duration',
    '-hours':  '-total_duration',
}

# Token.last_seen_at must be within this window to count as "online"
ONLINE_WINDOW     = timedelta(minutes=3)
MAX_PER_PAGE      = 50          # hard ceiling — prevents abuse
DEFAULT_PER_PAGE  = 25
LIVE_USERS_LIMIT  = 15          # max chips in the live bar
SEARCH_MAX_LEN    = 100         # truncate search input


# ════════════════════════════════════════════════════════════
#  PRIVATE HELPERS
# ════════════════════════════════════════════════════════════

def _get_online_ids():
    """
    Return a frozenset of Employee PKs who have been seen
    within ONLINE_WINDOW. Single query, no loops.
    """
    cutoff = timezone.now() - ONLINE_WINDOW
    return frozenset(
        Token.objects
        .filter(last_seen_at__gte=cutoff)
        .values_list('user_id', flat=True)
    )


def _validate_params(request):
    """
    Sanitise every GET parameter before it touches the ORM.
    Returns a plain dict of safe, typed values.
    """
    # ── page ──────────────────────────────────────────────
    try:
        page = max(1, int(request.GET.get('page', 1)))
    except (ValueError, TypeError):
        page = 1

    # ── per_page ──────────────────────────────────────────
    try:
        per_page = min(
            max(1, int(request.GET.get('per_page', DEFAULT_PER_PAGE))),
            MAX_PER_PAGE,
        )
    except (ValueError, TypeError):
        per_page = DEFAULT_PER_PAGE

    # ── dates ─────────────────────────────────────────────
    from_date = parse_date(request.GET.get('from_date', '') or '')
    to_date   = parse_date(request.GET.get('to_date',   '') or '')

    # ── role (whitelist) ──────────────────────────────────
    role = request.GET.get('role', '').strip().lower()
    if role not in VALID_ROLES:
        role = ''

    # ── status (whitelist) ────────────────────────────────
    status = request.GET.get('status', '').strip().lower()
    if status not in VALID_STATUSES:
        status = ''

    # ── search (length-limited, stripped) ─────────────────
    q = request.GET.get('q', '').strip()[:SEARCH_MAX_LEN]

    # ── sort (whitelist) ──────────────────────────────────
    sort = request.GET.get('sort', 'name').strip()
    if sort not in VALID_SORTS:
        sort = 'name'

    return {
        'page':      page,
        'per_page':  per_page,
        'from_date': from_date,
        'to_date':   to_date,
        'role':      role,
        'status':    status,
        'q':         q,
        'sort':      sort,
    }


def _build_annotation_filter(from_date, to_date):
    """
    Build the Q object used inside annotate(filter=...) calls.
    These target login_history__ (the reverse FK name).
    """
    q = Q()
    if from_date:
        q &= Q(login_history__session_date__gte=from_date)
    if to_date:
        q &= Q(login_history__session_date__lte=to_date)
    return q


def _build_history_filter(params):
    """
    Build the Q object for direct UserLoginHistory queries
    (used for summary totals — no login_history__ prefix).
    """
    q = Q()
    if params['from_date']:
        q &= Q(session_date__gte=params['from_date'])
    if params['to_date']:
        q &= Q(session_date__lte=params['to_date'])
    if params['role']:
        q &= Q(user__role=params['role'])
    if params['q']:
        search_q = params['q']
        q &= (
            Q(user__first_name__icontains=search_q) |
            Q(user__last_name__icontains=search_q)  |
            Q(user__email__icontains=search_q)
        )
    return q


def _build_filter_qs(params):
    """
    Build a URL-encoded query string (without 'page') for
    pagination link generation — safe, no manual string concat.
    """
    p = {}
    if params['q']:         p['q']         = params['q']
    if params['role']:      p['role']       = params['role']
    if params['status']:    p['status']     = params['status']
    if params['from_date']: p['from_date']  = params['from_date'].isoformat()
    if params['to_date']:   p['to_date']    = params['to_date'].isoformat()
    if params['sort'] and params['sort'] != 'name':
        p['sort'] = params['sort']
    return url_encode(p)


# ════════════════════════════════════════════════════════════
#  MAIN ANALYTICS VIEW
# ════════════════════════════════════════════════════════════

@login_required
@admin_required
def user_analytics(request):
    

    params = _validate_params(request)

    # DEFAULT TO TODAY IF NO DATE FILTER
    from django.utils.timezone import localdate
    if not params['from_date'] and not params['to_date']:
        today = localdate()
        params['from_date'] = today
        params['to_date'] = today

    ann_filter = _build_annotation_filter(params['from_date'], params['to_date'])

    #  REAL-TIME SESSION DURATION
    session_duration = ExpressionWrapper(
        Coalesce(
            F('login_history__logout_time'),
            timezone.now()
        ) - F('login_history__login_time'),
        output_field=DurationField(),
    )

    # Performance Optimization: Start with a lightweight queryset.
    # We only apply the specific annotation required for sorting to the full set.
    # All heavy annotations (Sum, Max, Count) are deferred until after pagination
    # to avoid expensive aggregations on the entire Employee table.
    employees_qs = Employee.objects.all()

    sort_key = params['sort'].lstrip('-')
    if sort_key == 'logins':
        employees_qs = employees_qs.annotate(total_logins=Count('login_history__id', filter=ann_filter))
    elif sort_key == 'idle':
        employees_qs = employees_qs.annotate(idle_logouts=Count('login_history__id', filter=ann_filter & Q(login_history__logout_reason='idle')))
    elif sort_key == 'hours':
        employees_qs = employees_qs.annotate(total_duration=Sum(session_duration, filter=ann_filter))

    online_ids = _get_online_ids()

    if params['role']:
        employees_qs = employees_qs.filter(role=params['role'])

    if params['q']:
        employees_qs = employees_qs.filter(
            Q(first_name__icontains=params['q']) |
            Q(last_name__icontains=params['q'])  |
            Q(email__icontains=params['q'])
        )

    if params['status'] == 'active':
        employees_qs = employees_qs.filter(id__in=online_ids)
    elif params['status'] == 'offline':
        employees_qs = employees_qs.exclude(id__in=online_ids)

    order_field = VALID_SORTS[params['sort']]
    employees_qs = employees_qs.order_by(order_field, 'first_name')

    total_users  = employees_qs.count()
    total_online = employees_qs.filter(id__in=online_ids).count()

    hist_filter = _build_history_filter(params)
    totals = UserLoginHistory.objects.filter(hist_filter).aggregate(
        sum_logins=Count('id'),
        sum_idle=Count('id', filter=Q(logout_reason='idle')),
    )

    total_logins = totals['sum_logins'] or 0
    total_idle   = totals['sum_idle']   or 0

    paginator = Paginator(employees_qs, params['per_page'])
    try:
        page_obj = paginator.page(params['page'])
    except (EmptyPage, PageNotAnInteger):
        page_obj = paginator.page(1)

    # Deferred Heavy Annotations: Apply ONLY to the 25-50 employees on the current page.
    page_ids = [emp.id for emp in page_obj.object_list]
    annotated_emps = Employee.objects.filter(id__in=page_ids).annotate(
        total_logins=Count('login_history__id', filter=ann_filter),
        idle_logouts=Count('login_history__id', filter=ann_filter & Q(login_history__logout_reason='idle')),
        total_duration=Sum(session_duration, filter=ann_filter),
        last_login_time=Max('login_history__login_time', filter=ann_filter),
        last_logout_time=Max('login_history__logout_time', filter=ann_filter & Q(login_history__logout_time__isnull=False)),
    )
    emp_map = {e.id: e for e in annotated_emps}

    analytics_data = []
    for emp in page_obj.object_list:
        # Retrieve the fully annotated object for this employee
        full_emp = emp_map.get(emp.id, emp)

        active_hours = 0.0
        if hasattr(full_emp, 'total_duration') and full_emp.total_duration:
            active_hours = round(full_emp.total_duration.total_seconds() / 3600, 1)

        analytics_data.append({
            'employee':     full_emp,
            'role':         full_emp.role,
            'email':        full_emp.email,
            'is_logged_in': full_emp.id in online_ids,
            'last_login':   getattr(full_emp, 'last_login_time', None),
            'last_logout':  getattr(full_emp, 'last_logout_time', None),
            'total_logins': getattr(full_emp, 'total_logins', 0) or 0,
            'idle_logouts': getattr(full_emp, 'idle_logouts', 0) or 0,
            'active_hours': active_hours,
        })

    available_roles = (
        Employee.objects
        .values_list('role', flat=True)
        .distinct()
        .order_by('role')
    )

    filter_qs = _build_filter_qs(params)

    return render(request, 'user_analytics.html', {
        'analytics_data':   analytics_data,
        'current_user':     request.user,

        'page_obj':         page_obj,
        'paginator':        paginator,
        'filter_qs':        filter_qs,

        'total_users':      total_users,
        'total_online':     total_online,
        'total_logins':     total_logins,
        'total_idle':       total_idle,

        'from_date':        params['from_date'].isoformat() if params['from_date'] else '',
        'to_date':          params['to_date'].isoformat()   if params['to_date']   else '',
        'role_filter':      params['role'],
        'status_filter':    params['status'],
        'search_q':         params['q'],
        'sort':             params['sort'],

        'available_roles':  available_roles,
    })
# ════════════════════════════════════════════════════════════
#  LIVE USERS ENDPOINT  (GET — polled every 30s by JS)
# ════════════════════════════════════════════════════════════

@login_required
def live_users(request):
    """
    Lightweight JSON endpoint for the live users strip.
    Admin-only. Returns at most LIVE_USERS_LIMIT entries.

    Response shape:
      { "count": int, "users": [{ "name", "role", "since" }] }

    Intentionally omits: email, token, ID, last_seen_at raw value.
    Target response time: <50ms (single indexed query).
    """
    if request.user.role != 'admin':
        return JsonResponse({'error': 'Forbidden'}, status=403)

    cutoff = timezone.now() - ONLINE_WINDOW

    # Single query — only fetches the 4 fields we expose
    tokens = (
        Token.objects
        .filter(last_seen_at__gte=cutoff)
        .select_related('user')
        .only('last_seen_at', 'user__first_name', 'user__last_name', 'user__role')
        .order_by('-last_seen_at')[:LIVE_USERS_LIMIT]
    )

    now   = timezone.now()
    users = []
    for t in tokens:
        full_name = f"{t.user.first_name} {t.user.last_name}".strip()
        users.append({
            'name':  full_name or 'Unknown',     # never expose email here
            'role':  t.user.role or '',
            'since': int((now - t.last_seen_at).total_seconds()),
        })

    return JsonResponse({'users': users, 'count': len(users)})
