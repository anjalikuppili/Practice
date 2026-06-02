import json
import logging
import re
import time

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.conf import settings
from django.urls import Resolver404, resolve
from prometheus_client import Counter, Histogram, REGISTRY


logger = logging.getLogger(__name__)

LABEL_SAFE_RE = re.compile(r"[^a-zA-Z0-9_.:-]+")
MAX_LABEL_LENGTH = 128
UNKNOWN_VIEW = "unresolved"
EXCEPTION_STATUS = "500"
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE"}
EXCLUDED_PATH_PREFIXES = (
    "/observability/",
    "/metrics",
    "/health",
    "/static/",
    "/media/",
    "/ws/",
)

LATENCY_BUCKETS = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.075,
    0.1,
    0.25,
    0.5,
    0.75,
    1.0,
    1.5,
    2.0,
    3.0,
    5.0,
    10.0,
)


def _get_or_create_metric(metric_name, factory):
    existing = getattr(REGISTRY, "_names_to_collectors", {}).get(metric_name)
    if existing is not None:
        return existing
    return factory()


REQUEST_LATENCY = _get_or_create_metric(
    "crm_request_latency_seconds",
    lambda: Histogram(
        "crm_request_latency_seconds",
        "CRM HTTP request latency by resolved Django view.",
        ("view", "method", "status"),
        buckets=LATENCY_BUCKETS,
    ),
)

REQUEST_COUNT = _get_or_create_metric(
    "crm_requests",
    lambda: Counter(
        "crm_requests",
        "CRM HTTP requests by resolved Django view.",
        ("view", "method", "status"),
    ),
)


def _normalize_label(value, fallback):
    if value is None:
        return fallback
    normalized = LABEL_SAFE_RE.sub("_", str(value).strip())
    normalized = normalized.strip("_")
    if not normalized:
        return fallback
    return normalized[:MAX_LABEL_LENGTH]


def _normalize_method(method):
    method = str(method or "").upper()
    return method if method in METHODS else "OTHER"


def _normalize_status(status_code):
    try:
        return str(int(status_code))
    except (TypeError, ValueError):
        return EXCEPTION_STATUS


def should_exclude_request(request):
    path = getattr(request, "path_info", None) or getattr(request, "path", "") or ""
    if any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in EXCLUDED_PATH_PREFIXES):
        return True
    if str(getattr(request, "META", {}).get("HTTP_UPGRADE", "")).lower() == "websocket":
        return True
    return False


def _view_from_match(resolver_match):
    if resolver_match is None:
        return None
    if resolver_match.view_name:
        return resolver_match.view_name
    url_name = getattr(resolver_match, "url_name", None)
    if url_name:
        namespace = getattr(resolver_match, "namespace", None)
        return f"{namespace}:{url_name}" if namespace else url_name
    func = getattr(resolver_match, "func", None)
    view_class = getattr(func, "view_class", None)
    if view_class is not None:
        return f"{view_class.__module__}.{view_class.__name__}"
    if func is not None:
        module = getattr(func, "__module__", "")
        name = getattr(func, "__qualname__", getattr(func, "__name__", "view"))
        return f"{module}.{name}" if module else name
    return None


def _resolve_view_name(request):
    view_name = _view_from_match(getattr(request, "resolver_match", None))
    if view_name:
        return _normalize_label(view_name, UNKNOWN_VIEW)

    try:
        match = resolve(request.path_info)
    except Resolver404:
        return UNKNOWN_VIEW
    except Exception:
        logger.debug(
            "request_metric_route_resolution_failed",
            extra={"path": getattr(request, "path", "")},
            exc_info=True,
        )
        return UNKNOWN_VIEW

    return _normalize_label(_view_from_match(match), UNKNOWN_VIEW)


class RequestMetricsMiddleware:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        self.is_async = iscoroutinefunction(get_response)
        self.warning_seconds = float(
            getattr(settings, "CRM_REQUEST_METRICS_WARNING_SECONDS", 1.0)
        )
        self.critical_seconds = float(
            getattr(settings, "CRM_REQUEST_METRICS_CRITICAL_SECONDS", 3.0)
        )
        if self.is_async:
            markcoroutinefunction(self)

    def __call__(self, request):
        if should_exclude_request(request):
            return self.get_response(request)
        if self.is_async:
            return self.__acall__(request)
        start = time.perf_counter()
        status_code = EXCEPTION_STATUS
        try:
            response = self.get_response(request)
            status_code = getattr(response, "status_code", status_code)
            return response
        finally:
            self._record(request, status_code, time.perf_counter() - start)

    async def __acall__(self, request):
        if should_exclude_request(request):
            return await self.get_response(request)
        start = time.perf_counter()
        status_code = EXCEPTION_STATUS
        try:
            response = await self.get_response(request)
            status_code = getattr(response, "status_code", status_code)
            return response
        finally:
            self._record(request, status_code, time.perf_counter() - start)

    def _record(self, request, status_code, duration_seconds):
        view = _resolve_view_name(request)
        method = _normalize_method(getattr(request, "method", None))
        status = _normalize_status(status_code)

        REQUEST_LATENCY.labels(view=view, method=method, status=status).observe(
            duration_seconds
        )
        REQUEST_COUNT.labels(view=view, method=method, status=status).inc()

        self._log_slow_request(request, view, method, status, duration_seconds)

    def _log_slow_request(self, request, view, method, status, duration_seconds):
        if duration_seconds <= self.warning_seconds:
            return

        duration_ms = round(duration_seconds * 1000, 2)
        payload = {
            "event": "slow_http_request",
            "view": view,
            "path": getattr(request, "path", ""),
            "method": method,
            "status": status,
            "duration_ms": duration_ms,
        }

        if duration_seconds > self.critical_seconds:
            logger.critical(json.dumps(payload, separators=(",", ":")), extra=payload)
        else:
            logger.warning(json.dumps(payload, separators=(",", ":")), extra=payload)
