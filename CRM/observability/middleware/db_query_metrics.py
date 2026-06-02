import time
from contextlib import ExitStack

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.conf import settings
from django.db import connections
from prometheus_client import Counter, Histogram

from observability.middleware.request_metrics import (
    _get_or_create_metric,
    _normalize_method,
    _resolve_view_name,
    should_exclude_request,
)


QUERY_COUNT_WARNING = 25
QUERY_COUNT_DANGER = 75
DB_DURATION_WARNING_SECONDS = 0.300
DB_DURATION_DANGER_SECONDS = 1.000
DB_RATIO_WARNING = 0.45
DB_RATIO_DANGER = 0.70

QUERY_COUNT_BUCKETS = (0, 1, 2, 5, 10, 15, 25, 50, 75, 100, 150, 250, 500)
DB_DURATION_BUCKETS = (
    0.001,
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.2,
    0.3,
    0.5,
    0.75,
    1.0,
    1.5,
    2.0,
    3.0,
    5.0,
)


REQUEST_DB_QUERIES = _get_or_create_metric(
    "crm_request_db_queries_total",
    lambda: Histogram(
        "crm_request_db_queries_total",
        "SQL query count per CRM HTTP request.",
        ("view", "method"),
        buckets=QUERY_COUNT_BUCKETS,
    ),
)

REQUEST_DB_DURATION = _get_or_create_metric(
    "crm_request_db_duration_seconds",
    lambda: Histogram(
        "crm_request_db_duration_seconds",
        "Cumulative SQL execution time per CRM HTTP request.",
        ("view", "method"),
        buckets=DB_DURATION_BUCKETS,
    ),
)

DB_HEAVY_REQUESTS = _get_or_create_metric(
    "crm_db_heavy_requests",
    lambda: Counter(
        "crm_db_heavy_requests",
        "CRM HTTP requests dominated by database execution.",
        ("view", "method", "severity"),
    ),
)

NPLUS1_SUSPECTED = _get_or_create_metric(
    "crm_request_nplus1_suspected",
    lambda: Counter(
        "crm_request_nplus1_suspected",
        "CRM HTTP requests with N+1-style query volume suspicion.",
        ("view", "method"),
    ),
)


class RequestDBQueryMetricsMiddleware:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        self.is_async = iscoroutinefunction(get_response)
        self.query_warn = int(
            getattr(settings, "CRM_DB_QUERY_COUNT_WARNING", QUERY_COUNT_WARNING)
        )
        self.query_danger = int(
            getattr(settings, "CRM_DB_QUERY_COUNT_DANGER", QUERY_COUNT_DANGER)
        )
        self.duration_warn = float(
            getattr(settings, "CRM_DB_DURATION_WARNING_SECONDS", DB_DURATION_WARNING_SECONDS)
        )
        self.duration_danger = float(
            getattr(settings, "CRM_DB_DURATION_DANGER_SECONDS", DB_DURATION_DANGER_SECONDS)
        )
        self.ratio_warn = float(
            getattr(settings, "CRM_DB_RATIO_WARNING", DB_RATIO_WARNING)
        )
        self.ratio_danger = float(
            getattr(settings, "CRM_DB_RATIO_DANGER", DB_RATIO_DANGER)
        )
        if self.is_async:
            markcoroutinefunction(self)

    def __call__(self, request):
        if should_exclude_request(request):
            return self.get_response(request)
        if self.is_async:
            return self.__acall__(request)

        state = {"count": 0, "db_seconds": 0.0}
        start = time.perf_counter()
        try:
            with self._wrap_connections(state):
                return self.get_response(request)
        finally:
            self._record(request, state, time.perf_counter() - start)

    async def __acall__(self, request):
        if should_exclude_request(request):
            return await self.get_response(request)

        state = {"count": 0, "db_seconds": 0.0}
        start = time.perf_counter()
        try:
            with self._wrap_connections(state):
                return await self.get_response(request)
        finally:
            self._record(request, state, time.perf_counter() - start)

    def _wrap_connections(self, state):
        stack = ExitStack()
        for connection in connections.all():
            stack.enter_context(connection.execute_wrapper(self._make_wrapper(state)))
        return stack

    def _make_wrapper(self, state):
        def wrapper(execute, sql, params, many, context):
            start = time.perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                state["count"] += 1
                state["db_seconds"] += time.perf_counter() - start

        return wrapper

    def _record(self, request, state, request_seconds):
        view = _resolve_view_name(request)
        method = _normalize_method(getattr(request, "method", None))
        query_count = int(state.get("count", 0))
        db_seconds = float(state.get("db_seconds", 0.0))
        db_ratio = db_seconds / request_seconds if request_seconds > 0 else 0.0

        REQUEST_DB_QUERIES.labels(view=view, method=method).observe(query_count)
        REQUEST_DB_DURATION.labels(view=view, method=method).observe(db_seconds)

        severity = classify_db_heavy_request(
            query_count,
            db_seconds,
            db_ratio,
            self.query_warn,
            self.query_danger,
            self.duration_warn,
            self.duration_danger,
            self.ratio_warn,
            self.ratio_danger,
        )
        if severity != "normal":
            DB_HEAVY_REQUESTS.labels(view=view, method=method, severity=severity).inc()

        if is_nplus1_suspected(query_count, db_seconds, db_ratio, self.query_warn):
            NPLUS1_SUSPECTED.labels(view=view, method=method).inc()


def classify_db_heavy_request(
    query_count,
    db_seconds,
    db_ratio,
    query_warn=QUERY_COUNT_WARNING,
    query_danger=QUERY_COUNT_DANGER,
    duration_warn=DB_DURATION_WARNING_SECONDS,
    duration_danger=DB_DURATION_DANGER_SECONDS,
    ratio_warn=DB_RATIO_WARNING,
    ratio_danger=DB_RATIO_DANGER,
):
    if query_count > query_danger or db_seconds > duration_danger or db_ratio > ratio_danger:
        return "danger"
    if query_count > query_warn or db_seconds > duration_warn or db_ratio > ratio_warn:
        return "warning"
    return "normal"


def is_nplus1_suspected(query_count, db_seconds, db_ratio, query_warn=QUERY_COUNT_WARNING):
    if query_count <= query_warn:
        return False
    if db_ratio >= DB_RATIO_WARNING:
        return True
    return query_count > query_warn * 2 and db_seconds >= 0.100
