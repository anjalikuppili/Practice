from datetime import datetime
import time
from django.shortcuts import render
from observability.services.prometheus_service import PrometheusService
from observability.services.celery_service import CeleryService
from observability.services.database_service import DatabaseService
from observability.services.performance_service import PerformanceService
from observability.services.redis_service import RedisService
from observability.services.errors_service import ErrorsService
from observability.services.timeline_service import TimelineService
from observability.services.telemetry_utils import (
    classify_exporter_availability,
    classify_freshness,
    classify_latency_ms,
    classify_percentage,
    classify_rate,
    classify_count,
    exporter_status_badge,
)
from django.contrib.auth.decorators import login_required
from core.decorators import admin_required



@login_required
@admin_required
def system_status(request):
    """
    Overview / Command Center view.
    Fetches core infrastructure health, app performance, and failure diagnostics.
    """
    # ── Summary strip & common metrics ──────────────────────────────────
    # Reuse _get_strip_context to avoid duplicating 4 Prometheus queries.
    context = _get_strip_context()
    
    cpu_usage = context["cpu_usage"]
    memory_usage = context["memory_usage"]
    avg_response_time = context["avg_response_time"]
    redis_hit_rate = context["redis_hit_rate"]

    # ── Additional Overview metrics ──────────────────────────────────────
    request_throughput = PrometheusService.query_request_throughput()
    redis_memory = PrometheusService.query_redis_memory()
    redis_clients = PrometheusService.query_redis_clients()

    # Diagnostic Data: Top Requested Endpoints
    top_endpoints_raw = PrometheusService.query_top_endpoints()
    
    top_endpoints = []
    for ep in top_endpoints_raw:
        # Traffic-based severity
        traffic_severity = "normal"
        if ep['rps'] > 5.0: traffic_severity = "danger"
        elif ep['rps'] > 1.0: traffic_severity = "warning"
        
        top_endpoints.append({
            **ep,
            "severity": traffic_severity
        })

    # Error Monitoring
    error_rate = PrometheusService.query_http_error_rate()
    error_percentage = PrometheusService.query_http_error_percentage()
    failing_endpoints_raw = PrometheusService.query_failing_endpoints()
    
    failing_endpoints = []
    for ep in failing_endpoints_raw:
        # Status-based severity
        status = ep.get('status', '')
        fail_severity = "normal"
        if status.startswith('5'): fail_severity = "danger"
        elif status == '403': fail_severity = "warning"
        
        failing_endpoints.append({
            **ep,
            "severity": fail_severity
        })

    # Celery & Worker Monitoring
    celery_workers = CeleryService.query_workers_online()
    celery_backlog = CeleryService.query_queue_backlog()
    celery_throughput = CeleryService.query_task_throughput()
    celery_failed = CeleryService.query_failed_tasks()

    # Infrastructure status probe (the "up" query)
    result = PrometheusService.query("up")
    services = []
    healthy_count = 0
    for item in result:
        metric = item.get("metric", {})
        value = item.get("value", [])
        status = str(value[1]) if len(value) > 1 else "0"
        if status == "1":
            healthy_count += 1
        services.append({
            "job": metric.get("job"),
            "instance": metric.get("instance"),
            "status": status
        })

    # ── Severity mapping ──────────────────────────────────────────────────
    # Combine core severity from strip context with overview-specific ones.
    severity = context["severity"]
    severity.update({
        "error_percentage": classify_percentage(error_percentage, warn=1, danger=5),
        "celery_backlog":   classify_count(celery_backlog, warn=20, danger=100),
        "celery_failed":    classify_rate(celery_failed, warn=0.1, danger=0.5),
    })

    down_count = len(services) - healthy_count

    context.update({
        "services": services,
        "healthy_count": healthy_count,
        "down_count": down_count,
        "request_throughput": request_throughput,
        "redis_memory": redis_memory,
        "redis_clients": redis_clients,
        "error_rate": error_rate,
        "error_percentage": error_percentage,
        "failing_endpoints": failing_endpoints,
        "celery_workers": celery_workers,
        "celery_backlog": celery_backlog,
        "celery_throughput": celery_throughput,
        "celery_failed": celery_failed,
        "top_endpoints": top_endpoints,
    })

    return render(request, "system_status.html", context)


def _get_strip_context():
    fetch_start = time.monotonic()

    cpu_usage = PrometheusService.query_cpu_usage()
    memory_usage = PrometheusService.query_memory_usage()
    avg_response_time = PrometheusService.query_average_response_time()
    redis_hit_rate = PrometheusService.query_redis_hit_rate()

    fetch_duration_s = round(time.monotonic() - fetch_start, 2)
    freshness = classify_freshness(fetch_duration_s)

    severity = {
        # Uses shared classifiers from telemetry_utils — thresholds defined once.
        "cpu":     classify_percentage(cpu_usage, warn=60, danger=80),
        "memory":  classify_percentage(memory_usage, warn=75, danger=90),
        "latency": classify_latency_ms(avg_response_time, warn=1000, danger=3000),
        "hit_rate": classify_percentage(redis_hit_rate, warn=50, danger=20, invert=True),
    }
    last_updated = datetime.now().strftime("%H:%M:%S")
    return {
        "cpu_usage": cpu_usage,
        "memory_usage": memory_usage,
        "avg_response_time": avg_response_time,
        "redis_hit_rate": redis_hit_rate,
        "severity": severity,
        "last_updated": last_updated,
        # ── Telemetry freshness ──────────────────────────────────────────
        "telemetry_fetch_ms":  round(fetch_duration_s * 1000),
        "telemetry_age_s":     fetch_duration_s,
        "telemetry_freshness": freshness,   # "fresh" | "delayed" | "stale"
    }


@login_required
@admin_required
def performance_dashboard(request):
    context = _get_strip_context()

    # ── Summary strip metrics ────────────────────────────────────────────
    # Reuse avg_response_time already fetched by _get_strip_context() —
    # avoids a duplicate Prometheus call for the same latency query.
    avg_latency = context["avg_response_time"]
    p95_latency = PerformanceService.query_p95_latency()
    p99_latency = PerformanceService.query_p99_latency()
    throughput = PrometheusService.query_request_throughput()
    error_pct = PrometheusService.query_http_error_percentage()
    active_requests = PerformanceService.query_active_requests()

    perf_severity = {
        "avg_latency":    classify_latency_ms(avg_latency, warn=500, danger=2000),
        "p95_latency":    classify_latency_ms(p95_latency, warn=500, danger=2000),
        "p99_latency":    classify_latency_ms(p99_latency, warn=500, danger=2000),
        "error_pct":      classify_percentage(error_pct, warn=1, danger=5),
        "throughput":     "normal",
        "active_requests": "normal",
    }

    # ── Endpoint intelligence from Phase 1 custom metrics ────────────────
    endpoint_intelligence = PerformanceService.query_endpoint_intelligence()
    endpoint_leaderboard = endpoint_intelligence["endpoint_leaderboard"]

    # ── Request method analytics ─────────────────────────────────────────
    request_methods = PerformanceService.query_request_methods()

    # ── Traffic intelligence ─────────────────────────────────────────────
    busiest_endpoints = endpoint_intelligence["busiest_endpoints"]

    # ── Latency diagnostics ──────────────────────────────────────────────
    latency_diagnostics = endpoint_intelligence["latency_diagnostics"]
    ajax_endpoints = endpoint_intelligence["ajax_endpoints"]
    db_intelligence = PerformanceService.query_db_intelligence(
        endpoint_intelligence.get("_endpoint_rows", [])
    )

    context.update({
        "avg_latency": avg_latency,
        "p95_latency": p95_latency,
        "p99_latency": p99_latency,
        "throughput": throughput,
        "error_pct": error_pct,
        "active_requests": active_requests,
        "perf_severity": perf_severity,
        "endpoint_leaderboard": endpoint_leaderboard,
        "request_methods": request_methods,
        "busiest_endpoints": busiest_endpoints,
        "latency_diagnostics": latency_diagnostics,
        "ajax_endpoints": ajax_endpoints,
        "db_intelligence": db_intelligence,
    })

    return render(request, "performance_dashboard.html", context)


@login_required
@admin_required
def redis_dashboard(request):
    context = _get_strip_context()

    # ── Health strip ─────────────────────────────────────────────────────
    memory_used_mb   = RedisService.query_memory_used_mb()
    memory_max_mb    = RedisService.query_memory_max_mb()
    memory_used_pct  = RedisService.query_memory_used_pct()
    hit_rate         = RedisService.query_hit_rate()
    connected_clients = RedisService.query_connected_clients()
    blocked_clients  = RedisService.query_blocked_clients()
    ops_per_sec      = RedisService.query_ops_per_sec()
    evictions_per_sec = RedisService.query_evictions_per_sec()

    # ── Cache effectiveness ──────────────────────────────────────────────
    hits_rate        = RedisService.query_hits_total_rate()
    misses_rate      = RedisService.query_misses_total_rate()
    expired_rate     = RedisService.query_expired_keys_rate()
    keyspace_size    = RedisService.query_keyspace_size()

    # Derived miss rate percentage
    total_rate = hits_rate + misses_rate
    miss_pct = round((misses_rate / total_rate * 100), 1) if total_rate > 0 else 0.0
    hit_pct  = round((hits_rate  / total_rate * 100), 1) if total_rate > 0 else 0.0

    # ── Pressure & saturation ────────────────────────────────────────────
    fragmentation_ratio  = RedisService.query_fragmentation_ratio()
    memory_rss_mb        = RedisService.query_memory_rss_mb()
    rejected_per_sec     = RedisService.query_rejected_connections()
    total_commands_rate  = RedisService.query_total_commands_rate()

    # ── Broker & realtime ────────────────────────────────────────────────
    pubsub_channels  = RedisService.query_pubsub_channels()
    pubsub_patterns  = RedisService.query_pubsub_patterns()
    connected_replicas = RedisService.query_connected_replicas()

    # ── Stability signals ────────────────────────────────────────────────
    rdb_age_seconds  = RedisService.query_rdb_last_save_age_seconds()
    aof_enabled      = RedisService.query_aof_enabled()
    uptime_seconds   = RedisService.query_uptime_seconds()

    # Uptime human-readable
    if uptime_seconds >= 86400:
        uptime_display = f"{uptime_seconds // 86400}d {(uptime_seconds % 86400) // 3600}h"
    elif uptime_seconds >= 3600:
        uptime_display = f"{uptime_seconds // 3600}h {(uptime_seconds % 3600) // 60}m"
    else:
        uptime_display = f"{uptime_seconds // 60}m"

    # RDB age human-readable
    if rdb_age_seconds is None:
        rdb_age_display = "--"
    elif rdb_age_seconds >= 3600:
        rdb_age_display = f"{rdb_age_seconds // 3600}h ago"
    elif rdb_age_seconds >= 60:
        rdb_age_display = f"{rdb_age_seconds // 60}m ago"
    else:
        rdb_age_display = f"{rdb_age_seconds}s ago"

    # ── Severity map ─────────────────────────────────────────────────────
    redis_severity = {
        "memory":       RedisService.classify_memory_sev(memory_used_pct),
        "hit_rate":     RedisService.classify_hit_rate_sev(hit_rate),
        "clients":      RedisService.classify_clients_sev(connected_clients),
        "blocked":      RedisService.classify_blocked_sev(blocked_clients),
        "evictions":    RedisService.classify_evictions_sev(evictions_per_sec),
        "fragmentation": RedisService.classify_fragmentation_sev(fragmentation_ratio),
        "rejected":     RedisService.classify_rejected_sev(rejected_per_sec),
        "ops":          "normal",
    }

    context.update({
        # health strip
        "memory_used_mb":    memory_used_mb,
        "memory_max_mb":     memory_max_mb,
        "memory_used_pct":   memory_used_pct,
        "hit_rate":          hit_rate,
        "connected_clients": connected_clients,
        "blocked_clients":   blocked_clients,
        "ops_per_sec":       ops_per_sec,
        "evictions_per_sec": evictions_per_sec,
        # cache effectiveness
        "hits_rate":         hits_rate,
        "misses_rate":       misses_rate,
        "hit_pct":           hit_pct,
        "miss_pct":          miss_pct,
        "expired_rate":      expired_rate,
        "keyspace_size":     keyspace_size,
        # pressure
        "fragmentation_ratio": fragmentation_ratio,
        "memory_rss_mb":     memory_rss_mb,
        "rejected_per_sec":  rejected_per_sec,
        "total_commands_rate": total_commands_rate,
        # broker
        "pubsub_channels":   pubsub_channels,
        "pubsub_patterns":   pubsub_patterns,
        "connected_replicas": connected_replicas,
        # stability
        "rdb_age_seconds":   rdb_age_seconds,
        "rdb_age_display":   rdb_age_display,
        "aof_enabled":       aof_enabled,
        "uptime_seconds":    uptime_seconds,
        "uptime_display":    uptime_display,
        # severity
        "redis_severity":    redis_severity,
    })

    return render(request, "redis_dashboard.html", context)


@login_required
@admin_required
def celery_dashboard(request):
    context = _get_strip_context()

    # ── Health strip ─────────────────────────────────────────────────────
    workers_online   = CeleryService.query_workers_online()
    queue_backlog    = CeleryService.query_queue_backlog()
    task_throughput  = CeleryService.query_task_throughput()
    failed_rate      = CeleryService.query_failed_tasks()
    retry_rate       = CeleryService.query_retry_rate()
    avg_runtime      = CeleryService.query_avg_task_runtime()

    # ── Queue intelligence ───────────────────────────────────────────────
    active_tasks     = CeleryService.query_active_tasks()
    reserved_tasks   = CeleryService.query_reserved_tasks()
    scheduled_tasks  = CeleryService.query_scheduled_tasks()
    queue_lengths    = CeleryService.query_queue_lengths()
    success_rate     = CeleryService.query_task_success_rate()
    p95_runtime      = CeleryService.query_p95_task_runtime()

    # ── Worker list ──────────────────────────────────────────────────────
    worker_list      = CeleryService.query_worker_list()

    # ── Derived values ───────────────────────────────────────────────────
    # Human-readable avg runtime
    if avg_runtime is None:
        avg_runtime_display = "--"
    elif avg_runtime >= 60:
        avg_runtime_display = f"{avg_runtime / 60:.1f}m"
    else:
        avg_runtime_display = f"{avg_runtime}s"

    # Queue saturation: total backlog vs active capacity
    total_queue_capacity = max(workers_online * 4, 1)  # rough: 4 concurrency per worker
    queue_saturation_pct = min(round((queue_backlog / total_queue_capacity) * 100, 1), 100.0)

    # Async stability signals
    stability_signals = []

    if workers_online == 0:
        stability_signals.append({
            "level": "danger",
            "title": "No workers online",
            "desc": "All Celery workers are offline. Async tasks will not be processed.",
        })

    if failed_rate > 2.0:
        stability_signals.append({
            "level": "danger",
            "title": "High task failure rate",
            "desc": f"{failed_rate}/s failures detected. Investigate task errors immediately.",
        })
    elif failed_rate > 0.5:
        stability_signals.append({
            "level": "warning",
            "title": "Elevated task failures",
            "desc": f"{failed_rate}/s failures. Monitor for escalation.",
        })

    if retry_rate > 0 and retry_rate >= failed_rate and retry_rate > 0.1:
        stability_signals.append({
            "level": "warning",
            "title": "Retry storm detected",
            "desc": f"Retry rate ({retry_rate}/s) ≥ failure rate ({failed_rate}/s). Tasks may be looping.",
        })

    if queue_backlog > 100:
        stability_signals.append({
            "level": "danger",
            "title": "Queue overloaded",
            "desc": f"{queue_backlog} tasks pending. Workers cannot keep up with current load.",
        })
    elif queue_backlog > 20:
        stability_signals.append({
            "level": "warning",
            "title": "Queue backlog growing",
            "desc": f"{queue_backlog} tasks pending. Consider scaling workers.",
        })

    if avg_runtime is not None and avg_runtime > 15:
        stability_signals.append({
            "level": "danger",
            "title": "Slow task execution",
            "desc": f"Average task runtime is {avg_runtime_display}. Tasks may be blocking workers.",
        })
    elif avg_runtime is not None and avg_runtime > 5:
        stability_signals.append({
            "level": "warning",
            "title": "Elevated task runtime",
            "desc": f"Average task runtime is {avg_runtime_display}. Review long-running tasks.",
        })

    # ── Severity map ─────────────────────────────────────────────────────
    celery_severity = {
        "workers":   CeleryService.classify_workers_sev(workers_online),
        "backlog":   CeleryService.classify_backlog_sev(queue_backlog),
        "failed":    CeleryService.classify_failed_sev(failed_rate),
        "retry":     CeleryService.classify_retry_sev(retry_rate, failed_rate),
        "runtime":   CeleryService.classify_runtime_sev(avg_runtime),
        "throughput": "normal",
    }

    context.update({
        # health strip
        "workers_online":      workers_online,
        "queue_backlog":       queue_backlog,
        "task_throughput":     task_throughput,
        "failed_rate":         failed_rate,
        "retry_rate":          retry_rate,
        "avg_runtime":         avg_runtime,
        "avg_runtime_display": avg_runtime_display,
        # queue intelligence
        "active_tasks":        active_tasks,
        "reserved_tasks":      reserved_tasks,
        "scheduled_tasks":     scheduled_tasks,
        "queue_lengths":       queue_lengths,
        "success_rate":        success_rate,
        "p95_runtime":         p95_runtime,
        "queue_saturation_pct": queue_saturation_pct,
        # workers
        "worker_list":         worker_list,
        # stability
        "stability_signals":   stability_signals,
        # severity
        "celery_severity":     celery_severity,
    })

    return render(request, "celery_dashboard.html", context)


@login_required
@admin_required
def errors_dashboard(request):
    context = _get_strip_context()

    # ── Health strip ─────────────────────────────────────────────────────
    total_error_rate    = ErrorsService.query_total_error_rate()
    rate_4xx            = ErrorsService.query_4xx_rate()
    rate_5xx            = ErrorsService.query_5xx_rate()
    error_pct           = ErrorsService.query_error_percentage()
    top_failing_ep      = ErrorsService.query_top_failing_endpoint()
    recurring_incidents = ErrorsService.query_recurring_incident_count()

    # ── Status breakdown ─────────────────────────────────────────────────
    status_breakdown    = ErrorsService.query_status_breakdown()

    # ── Endpoint failure table ───────────────────────────────────────────
    failing_endpoints   = ErrorsService.query_failing_endpoints(limit=15)

    # ── Incident diagnostics ─────────────────────────────────────────────
    noisy_endpoints     = ErrorsService.query_noisy_endpoints(limit=8)
    routes_500          = ErrorsService.query_500_routes(limit=8)
    routes_403          = ErrorsService.query_403_routes(limit=8)
    routes_404          = ErrorsService.query_404_routes(limit=8)

    # ── Severity map ─────────────────────────────────────────────────────
    err_severity = {
        "total":    ErrorsService.classify_total_error_sev(total_error_rate),
        "4xx":      ErrorsService.classify_4xx_sev(rate_4xx),
        "5xx":      ErrorsService.classify_5xx_sev(rate_5xx),
        "pct":      ErrorsService.classify_error_pct_sev(error_pct),
        "404":      ErrorsService.classify_404_sev(status_breakdown.get("404", 0.0)),
        "403":      ErrorsService.classify_403_sev(status_breakdown.get("403", 0.0)),
        "500":      ErrorsService.classify_500_sev(status_breakdown.get("500", 0.0)),
        "recurring": "danger" if recurring_incidents > 3 else (
                     "warning" if recurring_incidents > 0 else "normal"),
    }

    context.update({
        # health strip
        "total_error_rate":    total_error_rate,
        "rate_4xx":            rate_4xx,
        "rate_5xx":            rate_5xx,
        "error_pct":           error_pct,
        "top_failing_ep":      top_failing_ep,
        "recurring_incidents": recurring_incidents,
        # breakdown
        "status_breakdown":    status_breakdown,
        # endpoint table
        "failing_endpoints":   failing_endpoints,
        # incident diagnostics
        "noisy_endpoints":     noisy_endpoints,
        "routes_500":          routes_500,
        "routes_403":          routes_403,
        "routes_404":          routes_404,
        # severity
        "err_severity":        err_severity,
    })

    return render(request, "errors_dashboard.html", context)


@login_required
@admin_required
def ops_timeline_dashboard(request):
    context = _get_strip_context()

    # ── Build incident timeline ───────────────────────────────────────────
    # Pass strip context values so TimelineService can reuse already-fetched
    # metrics (avg_response_time, redis_hit_rate) instead of re-querying them.
    strip_signals = {
        "avg_response_time": context["avg_response_time"],
        "redis_hit_rate":    context["redis_hit_rate"],
        "cpu_pct":           context["cpu_usage"],
        "mem_pct":           context["memory_usage"],
    }
    incidents = TimelineService.build_incident_timeline(strip_signals=strip_signals)

    # ── Summary counters ─────────────────────────────────────────────────
    summary = TimelineService.build_incident_summary(incidents)

    # ── Recurring pattern panels ─────────────────────────────────────────
    recurring_500     = TimelineService.query_recurring_500_routes(limit=6)
    queue_pressure    = TimelineService.query_recurring_queue_pressure()
    redis_pressure    = TimelineService.query_redis_pressure_history()
    db_saturation     = TimelineService.query_db_saturation_signals()

    # ── Stability score label ─────────────────────────────────────────────
    score = summary["stability_score"]
    if score >= 80:
        stability_label = "stable"
        stability_sev   = "normal"
    elif score >= 50:
        stability_label = "degraded"
        stability_sev   = "warning"
    else:
        stability_label = "critical"
        stability_sev   = "danger"

    context.update({
        "incidents":        incidents,
        "summary":          summary,
        "recurring_500":    recurring_500,
        "queue_pressure":   queue_pressure,
        "redis_pressure":   redis_pressure,
        "db_saturation":    db_saturation,
        "stability_label":  stability_label,
        "stability_sev":    stability_sev,
    })

    return render(request, "timeline_dashboard.html", context)


@login_required
@admin_required
def database_dashboard(request):
    context = _get_strip_context()

    db_uptime          = DatabaseService.query_uptime()
    db_connections     = DatabaseService.query_active_connections()
    db_max_connections = DatabaseService.query_max_connections()
    db_qps             = DatabaseService.query_queries_per_second()
    db_slow_queries    = DatabaseService.query_slow_queries()
    db_buffer_usage    = DatabaseService.query_innodb_buffer_usage()
    db_buffer_hits     = DatabaseService.query_innodb_buffer_read_hits()

    # ── Exporter availability ─────────────────────────────────────────────
    # Classify based on the metrics we just fetched — no extra Prometheus call.
    db_avail = classify_exporter_availability(
        {
            "uptime":       db_uptime,
            "connections":  db_connections,
            "qps":          db_qps,
        },
        required_keys=["uptime", "connections", "qps"],
    )
    db_exporter_sev = exporter_status_badge(db_avail)

    # ── Severity map ─────────────────────────────────────────────────────
    # Guard against None — unavailable metrics get "none" for consistent UI fallback.
    db_severity = {
        "connections":  "none",
        "slow_queries": classify_rate(db_slow_queries, warn=1.0, danger=5.0),
        "buffer_usage": "none",
        "uptime":       "none",
    }

    if db_uptime is not None:
        db_severity["uptime"] = "normal" if db_uptime > 300 else "warning"

    if db_connections is not None and db_max_connections:
        conn_pct = (db_connections / db_max_connections * 100)
        db_severity["connections"] = classify_percentage(conn_pct, warn=60, danger=80)

    if db_buffer_usage is not None and db_buffer_hits is not None:
        if db_buffer_hits < 95:
            db_severity["buffer_usage"] = "danger"
        elif db_buffer_usage > 95:
            db_severity["buffer_usage"] = "warning"
        else:
            db_severity["buffer_usage"] = "normal"
    elif db_buffer_usage is not None:
        db_severity["buffer_usage"] = "warning" if db_buffer_usage > 95 else "normal"

    # Connection pressure percentage — None-safe
    conn_pct_display = None
    if db_connections is not None and db_max_connections:
        conn_pct_display = round((db_connections / db_max_connections) * 100, 1)

    context.update({
        "db_uptime":           db_uptime,
        "db_connections":      db_connections,
        "db_max_connections":  db_max_connections,
        "db_qps":              db_qps,
        "db_slow_queries":     db_slow_queries,
        "db_buffer_usage":     db_buffer_usage,
        "db_buffer_hits":      db_buffer_hits,
        "db_severity":         db_severity,
        "conn_pct_display":    conn_pct_display,
        # exporter availability
        "db_avail":            db_avail,
        "db_exporter_sev":     db_exporter_sev,
    })

    return render(request, "database_dashboard.html", context)
