"""
Timeline Service — Ops incident correlation and event intelligence layer.

Aggregates signals from all exporters to build a live incident timeline
and cross-system correlation map.

Design principle:
  All incidents are INFERRED from current metric snapshots, not from
  historical event streams (Prometheus has no event log). Each page load
  reflects the current operational state. Incidents are classified by
  severity and correlated across systems where multiple signals align.

Telemetry sources used:
  django-prometheus  — latency, error rates, throughput
  redis_exporter     — memory, hit rate, fragmentation, evictions
  celery-exporter    — workers, queue backlog, failure rate
  mysqld_exporter    — connections, slow queries
  node_exporter      — CPU, memory (via PrometheusService)
"""

from datetime import datetime
from observability.services.prometheus_service import PrometheusService


# ── Thresholds ────────────────────────────────────────────────────────────────

_T = {
    "latency_warn_ms":    500,
    "latency_crit_ms":    2000,
    "error_pct_warn":     3.0,
    "error_pct_crit":     8.0,
    "5xx_warn":           0.5,
    "5xx_crit":           2.0,
    "redis_hit_warn":     50.0,
    "redis_hit_crit":     20.0,
    "redis_frag_warn":    1.5,
    "redis_frag_crit":    2.0,
    "redis_evict_warn":   0.0,   # any eviction = warning
    "redis_evict_crit":   1.0,
    "celery_backlog_warn": 20,
    "celery_backlog_crit": 100,
    "celery_fail_warn":   0.5,
    "celery_fail_crit":   2.0,
    "celery_workers_crit": 0,    # 0 workers = danger
    "db_conn_warn_pct":   60.0,
    "db_conn_crit_pct":   80.0,
    "db_slow_warn":       1.0,
    "db_slow_crit":       5.0,
    "cpu_warn":           60.0,
    "cpu_crit":           80.0,
    "mem_warn":           75.0,
    "mem_crit":           90.0,
}


class TimelineService:

    # ── Raw signal collectors ─────────────────────────────────────────────

    @staticmethod
    def _collect_signals(strip_signals: dict | None = None) -> dict:
        """
        Collect all raw metric values needed for incident detection.
        Returns a flat dict of named signals. All values are safe defaults
        on Prometheus unavailability.

        strip_signals: optional dict of already-fetched values from _get_strip_context()
          to avoid duplicate Prometheus calls. Accepted keys:
            avg_response_time (ms, int|None), redis_hit_rate (%, float|None),
            cpu_pct (%, float|None), mem_pct (%, float|None)
        """
        s = {}
        pre = strip_signals or {}

        # HTTP / Django — reuse avg_response_time from strip if available
        if "avg_response_time" in pre:
            # Strip value is already in ms (int|None); convert to same type used below
            rt = pre["avg_response_time"]
            s["avg_latency_ms"] = float(rt) if rt is not None else None
        else:
            s["avg_latency_ms"] = _safe_round(
                PrometheusService._query_single_value(
                    "rate(django_http_requests_latency_including_middlewares_seconds_sum[5m]) / "
                    "rate(django_http_requests_latency_including_middlewares_seconds_count[5m])"
                ), scale=1000, decimals=0
            )
        s["error_pct"] = _safe_float(
            PrometheusService._query_single_value(
                'sum(rate(django_http_responses_total_by_status_total{status=~"4..|5.."}[5m])) / '
                'sum(rate(django_http_responses_total_by_status_total[5m])) * 100'
            ), default=0.0, decimals=2
        )
        s["rate_5xx"] = _safe_float(
            PrometheusService._query_single_value(
                'sum(rate(django_http_responses_total_by_status_total{status=~"5.."}[5m]))'
            ), default=0.0, decimals=2
        )
        s["throughput"] = _safe_float(
            PrometheusService._query_single_value(
                "sum(rate(django_http_requests_total_by_method_total[1m]))"
            ), default=0.0, decimals=1
        )

        # Redis — reuse hit_rate from strip if available
        if "redis_hit_rate" in pre:
            s["redis_hit_rate"] = pre["redis_hit_rate"]  # already float|None
        else:
            s["redis_hit_rate"] = _safe_float(
                PrometheusService._query_single_value(
                    "(rate(redis_keyspace_hits_total[1m]) / "
                    "(rate(redis_keyspace_hits_total[1m]) + rate(redis_keyspace_misses_total[1m]))) * 100"
                ), default=None
            )
        s["redis_frag"] = _safe_float(
            PrometheusService._query_single_value("redis_mem_fragmentation_ratio"),
            default=None
        )
        s["redis_evictions"] = _safe_float(
            PrometheusService._query_single_value("rate(redis_evicted_keys_total[1m])"),
            default=0.0, decimals=2
        )
        s["redis_blocked"] = _safe_int(
            PrometheusService._query_single_value("redis_blocked_clients"), default=0
        )
        s["redis_memory_pct"] = _safe_float(
            PrometheusService._query_single_value(
                "redis_memory_used_bytes / redis_config_maxmemory * 100"
            ), default=None
        )

        # Celery
        s["celery_workers"] = _safe_int(
            PrometheusService._query_single_value("sum(celery_workers)"), default=0
        )
        s["celery_backlog"] = _safe_int(
            PrometheusService._query_single_value("sum(celery_queue_length)"), default=0
        )
        s["celery_fail_rate"] = _safe_float(
            PrometheusService._query_single_value(
                'sum(rate(celery_tasks_total{state="FAILURE"}[5m]))'
            ), default=0.0, decimals=2
        )
        s["celery_retry_rate"] = _safe_float(
            PrometheusService._query_single_value(
                'sum(rate(celery_tasks_total{state="RETRY"}[5m]))'
            ), default=0.0, decimals=2
        )

        # Database
        s["db_connections"] = _safe_int(
            PrometheusService._query_single_value("mysql_global_status_threads_connected"),
            default=0
        )
        s["db_max_connections"] = _safe_int(
            PrometheusService._query_single_value("mysql_global_variables_max_connections"),
            default=200
        )
        s["db_slow_queries"] = _safe_float(
            PrometheusService._query_single_value("rate(mysql_global_status_slow_queries[1m])"),
            default=0.0, decimals=2
        )

        # Infrastructure — reuse CPU/memory from strip if available
        if "cpu_pct" in pre:
            s["cpu_pct"] = pre["cpu_pct"]  # already float|None
        else:
            s["cpu_pct"] = _safe_float(
                PrometheusService._query_single_value(
                    '100 - (avg by(instance)(irate(node_cpu_seconds_total{mode="idle"}[1m])) * 100)'
                ), default=None
            )

        if "mem_pct" in pre:
            s["mem_pct"] = pre["mem_pct"]  # already float|None
        else:
            s["mem_pct"] = _safe_float(
                PrometheusService._query_single_value(
                    "((node_memory_MemTotal_bytes - node_memory_MemAvailable_bytes) "
                    "/ node_memory_MemTotal_bytes) * 100"
                ), default=None
            )

        # Derived
        s["db_conn_pct"] = (
            round(s["db_connections"] / s["db_max_connections"] * 100, 1)
            if s["db_max_connections"] > 0 else 0.0
        )

        return s

    # ── Incident builder ──────────────────────────────────────────────────

    @staticmethod
    def build_incident_timeline(strip_signals: dict | None = None) -> list[dict]:
        """
        Returns a list of incident dicts, sorted by severity (danger first).
        Each incident:
          { title, severity, systems, summary, hint, ts }

        All incidents are inferred from current metric state.
        """
        s = TimelineService._collect_signals(strip_signals=strip_signals)
        ts = datetime.now().strftime("%H:%M:%S")
        incidents = []

        def add(title, severity, systems, summary, hint=""):
            incidents.append({
                "title":    title,
                "severity": severity,
                "systems":  systems,
                "summary":  summary,
                "hint":     hint,
                "ts":       ts,
            })

        # ── Infrastructure ────────────────────────────────────────────────
        if s["cpu_pct"] is not None:
            if s["cpu_pct"] > _T["cpu_crit"]:
                add(
                    "CPU saturation",
                    "danger",
                    ["Infrastructure"],
                    f"CPU at {s['cpu_pct']:.1f}% — host is under heavy load.",
                    "Check for runaway processes or unexpected traffic spikes.",
                )
            elif s["cpu_pct"] > _T["cpu_warn"]:
                add(
                    "Elevated CPU usage",
                    "warning",
                    ["Infrastructure"],
                    f"CPU at {s['cpu_pct']:.1f}% — approaching saturation.",
                    "Monitor for further increase.",
                )

        if s["mem_pct"] is not None:
            if s["mem_pct"] > _T["mem_crit"]:
                add(
                    "Memory pressure",
                    "danger",
                    ["Infrastructure"],
                    f"Host memory at {s['mem_pct']:.1f}% — OOM risk.",
                    "Identify memory-heavy processes. Consider scaling.",
                )
            elif s["mem_pct"] > _T["mem_warn"]:
                add(
                    "Elevated memory usage",
                    "warning",
                    ["Infrastructure"],
                    f"Host memory at {s['mem_pct']:.1f}%.",
                    "Monitor for further growth.",
                )

        # ── HTTP / Application ────────────────────────────────────────────
        if s["avg_latency_ms"] is not None:
            if s["avg_latency_ms"] > _T["latency_crit_ms"]:
                add(
                    "Critical latency spike",
                    "danger",
                    ["Application"],
                    f"Average response time is {s['avg_latency_ms']}ms — well above threshold.",
                    "Check slow DB queries, Redis misses, and Celery backlog.",
                )
            elif s["avg_latency_ms"] > _T["latency_warn_ms"]:
                add(
                    "Elevated response latency",
                    "warning",
                    ["Application"],
                    f"Average response time is {s['avg_latency_ms']}ms.",
                    "Investigate slow endpoints in the Performance dashboard.",
                )

        if s["rate_5xx"] > _T["5xx_crit"]:
            add(
                "High 5xx error rate",
                "danger",
                ["Application"],
                f"{s['rate_5xx']}/s server errors — application is failing.",
                "Check Errors dashboard for recurring 500 routes.",
            )
        elif s["rate_5xx"] > _T["5xx_warn"]:
            add(
                "Elevated 5xx errors",
                "warning",
                ["Application"],
                f"{s['rate_5xx']}/s server errors.",
                "Review Errors dashboard for affected routes.",
            )

        if s["error_pct"] > _T["error_pct_crit"]:
            add(
                "Critical error percentage",
                "danger",
                ["Application"],
                f"{s['error_pct']}% of all requests are failing.",
                "Immediate investigation required.",
            )
        elif s["error_pct"] > _T["error_pct_warn"]:
            add(
                "Elevated error rate",
                "warning",
                ["Application"],
                f"{s['error_pct']}% of requests returning errors.",
                "Check Errors dashboard.",
            )

        # ── Redis ─────────────────────────────────────────────────────────
        if s["redis_hit_rate"] is not None:
            if s["redis_hit_rate"] < _T["redis_hit_crit"]:
                add(
                    "Redis cache critically degraded",
                    "danger",
                    ["Redis"],
                    f"Cache hit rate at {s['redis_hit_rate']}% — most requests are missing cache.",
                    "Check keyspace size, TTL configuration, and eviction policy.",
                )
            elif s["redis_hit_rate"] < _T["redis_hit_warn"]:
                add(
                    "Redis cache hit rate low",
                    "warning",
                    ["Redis"],
                    f"Cache hit rate at {s['redis_hit_rate']}%.",
                    "Review cache warming strategy.",
                )

        if s["redis_evictions"] > _T["redis_evict_crit"]:
            add(
                "Redis evicting keys",
                "danger",
                ["Redis"],
                f"{s['redis_evictions']}/s key evictions — maxmemory limit reached.",
                "Increase Redis maxmemory or reduce key TTLs.",
            )
        elif s["redis_evictions"] > _T["redis_evict_warn"]:
            add(
                "Redis key evictions detected",
                "warning",
                ["Redis"],
                f"{s['redis_evictions']}/s evictions — memory pressure building.",
                "Monitor memory usage trend.",
            )

        if s["redis_frag"] is not None:
            if s["redis_frag"] > _T["redis_frag_crit"] or s["redis_frag"] < 0.9:
                add(
                    "Redis memory fragmentation",
                    "danger",
                    ["Redis"],
                    f"Fragmentation ratio at {s['redis_frag']} — memory is inefficiently allocated.",
                    "Consider MEMORY PURGE or Redis restart during low-traffic window.",
                )
            elif s["redis_frag"] > _T["redis_frag_warn"]:
                add(
                    "Redis fragmentation elevated",
                    "warning",
                    ["Redis"],
                    f"Fragmentation ratio at {s['redis_frag']}.",
                    "Monitor for further increase.",
                )

        if s["redis_blocked"] > 0:
            add(
                "Redis clients blocked",
                "warning",
                ["Redis", "Celery"],
                f"{s['redis_blocked']} client(s) blocked on BLPOP/BRPOP — async consumers waiting.",
                "Normal if Celery workers are active. Investigate if count is growing.",
            )

        # ── Celery ────────────────────────────────────────────────────────
        if s["celery_workers"] == 0:
            add(
                "No Celery workers online",
                "danger",
                ["Celery"],
                "All workers are offline. Async tasks will not be processed.",
                "Restart Celery workers immediately.",
            )

        if s["celery_backlog"] > _T["celery_backlog_crit"]:
            add(
                "Celery queue overloaded",
                "danger",
                ["Celery"],
                f"{s['celery_backlog']} tasks pending — workers cannot keep up.",
                "Scale workers or investigate slow task execution.",
            )
        elif s["celery_backlog"] > _T["celery_backlog_warn"]:
            add(
                "Celery queue backlog growing",
                "warning",
                ["Celery"],
                f"{s['celery_backlog']} tasks pending.",
                "Consider adding workers.",
            )

        if s["celery_fail_rate"] > _T["celery_fail_crit"]:
            add(
                "High Celery task failure rate",
                "danger",
                ["Celery"],
                f"{s['celery_fail_rate']}/s task failures.",
                "Check Celery logs for exception details.",
            )
        elif s["celery_fail_rate"] > _T["celery_fail_warn"]:
            add(
                "Elevated Celery failures",
                "warning",
                ["Celery"],
                f"{s['celery_fail_rate']}/s task failures.",
                "Monitor for escalation.",
            )

        if (s["celery_retry_rate"] > 0
                and s["celery_retry_rate"] >= s["celery_fail_rate"]
                and s["celery_retry_rate"] > 0.1):
            add(
                "Celery retry storm",
                "warning",
                ["Celery"],
                f"Retry rate ({s['celery_retry_rate']}/s) ≥ failure rate ({s['celery_fail_rate']}/s).",
                "Tasks may be looping. Check retry logic and external dependencies.",
            )

        # ── Database ──────────────────────────────────────────────────────
        if s["db_conn_pct"] > _T["db_conn_crit_pct"]:
            add(
                "Database connection saturation",
                "danger",
                ["Database"],
                f"DB connections at {s['db_conn_pct']}% of max ({s['db_connections']}/{s['db_max_connections']}).",
                "Check for connection leaks or increase max_connections.",
            )
        elif s["db_conn_pct"] > _T["db_conn_warn_pct"]:
            add(
                "Database connections elevated",
                "warning",
                ["Database"],
                f"DB connections at {s['db_conn_pct']}% of max.",
                "Monitor for further growth.",
            )

        if s["db_slow_queries"] > _T["db_slow_crit"]:
            add(
                "High slow query rate",
                "danger",
                ["Database"],
                f"{s['db_slow_queries']}/s slow queries — DB is under stress.",
                "Review EXPLAIN plans for top queries.",
            )
        elif s["db_slow_queries"] > _T["db_slow_warn"]:
            add(
                "Slow queries detected",
                "warning",
                ["Database"],
                f"{s['db_slow_queries']}/s slow queries.",
                "Check Database dashboard for details.",
            )

        # ── Cross-system correlations ─────────────────────────────────────
        TimelineService._add_correlations(s, incidents, ts)

        # Sort: danger first, then warning, then normal
        order = {"danger": 0, "warning": 1, "normal": 2}
        incidents.sort(key=lambda x: order.get(x["severity"], 2))

        return incidents

    @staticmethod
    def _add_correlations(s: dict, incidents: list, ts: str) -> None:
        """
        Append cross-system correlation incidents when multiple signals align.
        These are INFERRED — clearly labelled as correlated observations.
        """
        def add(title, severity, systems, summary, hint=""):
            incidents.append({
                "title":    title,
                "severity": severity,
                "systems":  systems,
                "summary":  summary,
                "hint":     hint,
                "ts":       ts,
                "correlated": True,
            })

        # Latency ↔ DB saturation
        latency_high = (s["avg_latency_ms"] is not None
                        and s["avg_latency_ms"] > _T["latency_warn_ms"])
        db_conn_high = s["db_conn_pct"] > _T["db_conn_warn_pct"]
        db_slow_high = s["db_slow_queries"] > _T["db_slow_warn"]

        if latency_high and (db_conn_high or db_slow_high):
            add(
                "Latency ↔ DB pressure correlation",
                "warning",
                ["Application", "Database"],
                "Elevated response latency coincides with database connection pressure or slow queries.",
                "Database saturation is likely contributing to API latency. Review DB dashboard.",
            )

        # Redis degradation ↔ Celery backlog
        redis_hit_low = (s["redis_hit_rate"] is not None
                         and s["redis_hit_rate"] < _T["redis_hit_warn"])
        celery_backlog_high = s["celery_backlog"] > _T["celery_backlog_warn"]

        if redis_hit_low and celery_backlog_high:
            add(
                "Redis ↔ Celery throughput correlation",
                "warning",
                ["Redis", "Celery"],
                "Low Redis hit rate coincides with growing Celery queue backlog.",
                "Redis memory pressure may be affecting async task throughput. Check eviction policy.",
            )

        # 5xx errors ↔ workers offline
        errors_high = s["rate_5xx"] > _T["5xx_warn"]
        workers_down = s["celery_workers"] == 0

        if errors_high and workers_down:
            add(
                "5xx errors ↔ workers offline correlation",
                "danger",
                ["Application", "Celery"],
                "Server errors are occurring while all Celery workers are offline.",
                "Background processing failures may be causing HTTP 500s. Restart workers.",
            )

        # Redis fragmentation ↔ latency
        redis_frag_high = (s["redis_frag"] is not None
                           and s["redis_frag"] > _T["redis_frag_warn"])

        if redis_frag_high and latency_high:
            add(
                "Redis fragmentation ↔ latency correlation",
                "warning",
                ["Redis", "Application"],
                "Redis memory fragmentation is elevated while API latency is high.",
                "Fragmented Redis memory increases lookup overhead. Consider MEMORY PURGE.",
            )

        # Cache miss ↔ response time
        if redis_hit_low and latency_high:
            add(
                "Cache miss ↔ response time correlation",
                "warning",
                ["Redis", "Application"],
                "Low cache hit rate coincides with elevated response latency.",
                "Cache misses force DB lookups, increasing response time. Review cache warming.",
            )

        # DB slow queries ↔ Celery failures
        if db_slow_high and s["celery_fail_rate"] > _T["celery_fail_warn"]:
            add(
                "DB slow queries ↔ Celery failures correlation",
                "warning",
                ["Database", "Celery"],
                "Slow DB queries coincide with elevated Celery task failures.",
                "Tasks that depend on DB may be timing out. Check task DB query patterns.",
            )

    # ── Incident summary counters ─────────────────────────────────────────

    @staticmethod
    def build_incident_summary(incidents: list[dict]) -> dict:
        """
        Returns summary counts from a pre-built incident list.
        { total, critical, warning, affected_systems, recurring, stability_score }
        """
        critical = sum(1 for i in incidents if i["severity"] == "danger")
        warning  = sum(1 for i in incidents if i["severity"] == "warning")
        total    = len(incidents)

        # Unique affected systems
        systems: set[str] = set()
        for inc in incidents:
            for sys in inc.get("systems", []):
                systems.add(sys)

        # Recurring = correlated incidents (multi-system)
        recurring = sum(1 for i in incidents if i.get("correlated", False))

        # Stability score: 100 - (critical*20 + warning*5), floor 0
        stability = max(0, 100 - (critical * 20) - (warning * 5))

        return {
            "total":            total,
            "critical":         critical,
            "warning":          warning,
            "affected_systems": sorted(systems),
            "affected_count":   len(systems),
            "recurring":        recurring,
            "stability_score":  stability,
        }

    # ── Recurring pattern collectors ─────────────────────────────────────

    @staticmethod
    def query_recurring_500_routes(limit: int = 6) -> list[dict]:
        """Top routes with persistent 500 errors (5m rate > 0)."""
        query = (
            f'topk({limit}, sum by (view, method) ('
            'rate(django_http_responses_total_by_status_view_method_total{status="500"}[5m])'
            ') > 0)'
        )
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return []
        routes = []
        for item in result:
            metric = item.get("metric", {})
            val    = item.get("value", [])
            if len(val) < 2:
                continue
            try:
                rate = round(float(val[1]), 3)
            except (TypeError, ValueError):
                continue
            if rate == 0:
                continue
            routes.append({
                "view":   metric.get("view", "unknown"),
                "method": metric.get("method", "GET").upper(),
                "rate":   rate,
            })
        return sorted(routes, key=lambda x: x["rate"], reverse=True)

    @staticmethod
    def query_recurring_queue_pressure() -> dict:
        """Returns current queue backlog and per-queue breakdown."""
        total = PrometheusService._query_single_value("sum(celery_queue_length)")
        result = PrometheusService.query("celery_queue_length")
        queues = []
        if result and not isinstance(result, dict):
            for item in result:
                name = item.get("metric", {}).get("queue_name", "default")
                val  = item.get("value", [])
                if len(val) < 2:
                    continue
                try:
                    length = int(float(val[1]))
                except (TypeError, ValueError):
                    continue
                if length > 0:
                    queues.append({"queue_name": name, "length": length})
        queues.sort(key=lambda x: x["length"], reverse=True)
        return {
            "total":  int(total) if total is not None else 0,
            "queues": queues[:6],
        }

    @staticmethod
    def query_redis_pressure_history() -> dict:
        """
        Returns current Redis pressure signals for the recurring patterns panel.
        { evictions, frag_ratio, hit_rate, blocked_clients }
        """
        return {
            "evictions": _safe_float(
                PrometheusService._query_single_value("rate(redis_evicted_keys_total[1m])"),
                default=0.0, decimals=2
            ),
            "frag_ratio": _safe_float(
                PrometheusService._query_single_value("redis_mem_fragmentation_ratio"),
                default=None
            ),
            "hit_rate": _safe_float(
                PrometheusService._query_single_value(
                    "(rate(redis_keyspace_hits_total[1m]) / "
                    "(rate(redis_keyspace_hits_total[1m]) + rate(redis_keyspace_misses_total[1m]))) * 100"
                ), default=None
            ),
            "blocked_clients": _safe_int(
                PrometheusService._query_single_value("redis_blocked_clients"), default=0
            ),
        }

    @staticmethod
    def query_db_saturation_signals() -> dict:
        """
        Returns current DB saturation signals for the recurring patterns panel.
        { conn_pct, slow_rate, connections, max_connections }
        """
        connections     = _safe_int(
            PrometheusService._query_single_value("mysql_global_status_threads_connected"), default=0
        )
        max_connections = _safe_int(
            PrometheusService._query_single_value("mysql_global_variables_max_connections"), default=200
        )
        slow_rate = _safe_float(
            PrometheusService._query_single_value("rate(mysql_global_status_slow_queries[1m])"),
            default=0.0, decimals=2
        )
        conn_pct = round(connections / max_connections * 100, 1) if max_connections > 0 else 0.0
        return {
            "connections":     connections,
            "max_connections": max_connections,
            "conn_pct":        conn_pct,
            "slow_rate":       slow_rate,
        }


# ── Private helpers ───────────────────────────────────────────────────────────

def _safe_float(value, default=0.0, decimals: int = 2):
    if value is None:
        return default
    try:
        return round(float(value), decimals)
    except (TypeError, ValueError):
        return default


def _safe_int(value, default: int = 0) -> int:
    if value is None:
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _safe_round(value, scale: float = 1.0, decimals: int = 2):
    """Multiply by scale then round. Returns None if value is None."""
    if value is None:
        return None
    try:
        return round(float(value) * scale, decimals)
    except (TypeError, ValueError):
        return None
