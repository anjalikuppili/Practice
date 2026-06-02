import json
import logging
import time
from collections import defaultdict
from functools import wraps

import psutil
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .redis_client import get_redis_client
from .middleware import RECENT_REQUESTS_KEY
from .utils import (
    analyze_alerts,
    collect_metrics,
    get_connection_stats,
    get_metrics_history,
    get_processlist,
    get_recent_requests,
    get_request_count,
    get_system_metrics,
    get_top_hosts,
)

logger = logging.getLogger(__name__)


def admin_only(view_func):
    """Requires login + role == 'admin'."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if getattr(request.user, "role", "") != "admin":
            logger.warning(
                "[db_monitor] Access denied for user %s (role=%s)",
                getattr(request.user, "email", "?"),
                getattr(request.user, "role", "?"),
            )
            return HttpResponseForbidden("<h3>403 - Admin access required.</h3>")
        return view_func(request, *args, **kwargs)

    return _wrapped


@admin_only
def dashboard(request):
    """Renders the real-time DB monitor dashboard."""
    return render(request, "db_dashboard.html")


@admin_only
@require_GET
def api_metrics(request):
    """
    REST fallback endpoint.
    Returns latest metrics + processlist + Redis history.
    """
    metrics = collect_metrics()
    processlist = get_processlist()
    alerts = analyze_alerts(metrics)
    history = get_metrics_history()
    request_count = get_request_count()
    recent_requests = get_recent_requests()

    return JsonResponse(
        {
            "metrics": metrics,
            "processlist": processlist,
            "alerts": alerts,
            "history": history,
            "connection_stats": get_connection_stats(),
            "top_hosts": get_top_hosts(),
            "system": get_system_metrics(),
            "worker": get_worker_status(),
            "rps": request_count,
            "slow_apis": recent_requests,
            "request_count": request_count,
            "recent_requests": recent_requests,
        }
    )


def get_worker_status():
    try:
        redis_client = get_redis_client()
        last = redis_client.get("db_monitor_worker_heartbeat")

        if not last:
            return {"status": "down"}

        diff = time.time() - float(last)
        return {
            "status": "ok" if diff < 20 else "stale",
            "last_seen": diff,
        }
    except Exception:
        return {"status": "unknown"}
    
#------------------------------


@admin_only
def system_monitor_page(request):
    """Renders the System Monitor dashboard."""
    return render(request, "system_monitor.html")
 
 
@admin_only
@require_GET
def system_monitor_api(request):
    """
    REST endpoint polled by /system-monitor/ every 8 s.
    Reuses existing Redis client + middleware key – no new dependencies.
    """
    redis_client = get_redis_client()
 
    # ── Recent requests from Redis (written by RequestMonitoringMiddleware) ──
    raw = redis_client.lrange(RECENT_REQUESTS_KEY, 0, -1)
    recent = []
    for r in raw:
        try:
            recent.append(json.loads(r))
        except Exception:
            pass
 
    # ── Errors  (non-2xx status codes) ──────────────────────────────────────
    errors = [
        {
            "path":      r.get("path",   ""),
            "method":    r.get("method", "GET"),
            "error":     f"HTTP {r.get('status', '?')}",
            "timestamp": r.get("timestamp", time.time()),
        }
        for r in recent
        if isinstance(r.get("status"), int) and r["status"] >= 400
    ]
 
    # ── API stats  (aggregated per path) ────────────────────────────────────
    buckets = defaultdict(lambda: {"times": [], "count": 0})
    for r in recent:
        p = r.get("path", "")
        buckets[p]["times"].append(float(r.get("time", 0)))
        buckets[p]["count"] += 1
 
    api_stats = [
        {
            "path":     path,
            "count":    v["count"],
            "avg_time": round(sum(v["times"]) / len(v["times"]), 3) if v["times"] else 0,
            "max_time": round(max(v["times"]), 3)                   if v["times"] else 0,
        }
        for path, v in buckets.items()
    ]
 
    # ── Redis info ───────────────────────────────────────────────────────────
    try:
        info    = redis_client.info()
        hits    = info.get("keyspace_hits",   0)
        misses  = info.get("keyspace_misses", 0)
        total   = hits + misses
        redis_data = {
            "connected_clients": info.get("connected_clients", 0),
            "used_memory":       info.get("used_memory_human", "N/A"),
            "hit_rate":          round(hits / total * 100, 1) if total else 100.0,
        }
    except Exception:
        redis_data = {"connected_clients": 0, "used_memory": "N/A", "hit_rate": 0.0}
 
    # ── Disk ─────────────────────────────────────────────────────────────────
    try:
        d = psutil.disk_usage("/")
        disk_data = {
            "total_gb": round(d.total / 1024 ** 3, 1),
            "used_gb":  round(d.used  / 1024 ** 3, 1),
            "percent":  d.percent,
        }
    except Exception:
        disk_data = {"total_gb": 0, "used_gb": 0, "percent": 0}
 
    # ── Celery queue length (default Redis queue) ────────────────────────────
    try:
        celery_data = {"queue_length": redis_client.llen("celery")}
    except Exception:
        celery_data = {"queue_length": 0}
 
    return JsonResponse(
        {
            "errors":    errors[:20],
            "api_stats": api_stats,
            "redis":     redis_data,
            "disk":      disk_data,
            "celery":    celery_data,
        }
    )
 
 