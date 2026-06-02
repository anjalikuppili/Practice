"""
Performance Service — Prometheus-backed APM data layer.

Provides safe PromQL queries for the Performance dashboard.
All methods return safe defaults on empty metrics or Prometheus errors.
"""

import math

from observability.services.prometheus_service import PrometheusService


CRM_LATENCY = "crm_request_latency_seconds"
CRM_REQUESTS = "crm_requests_total"
CRM_DB_QUERIES = "crm_request_db_queries_total"
CRM_DB_DURATION = "crm_request_db_duration_seconds"
CRM_DB_HEAVY = "crm_db_heavy_requests_total"
CRM_NPLUS1 = "crm_request_nplus1_suspected_total"
QUERY_WINDOW = "5m"
MIN_ENDPOINT_RPS = 0.003
DB_QUERY_WARN = 25
DB_QUERY_DANGER = 75
DB_DURATION_WARN_MS = 300
DB_DURATION_DANGER_MS = 1000
DB_RATIO_WARN = 45
DB_RATIO_DANGER = 70


class PerformanceService:

    # ── Summary Strip ────────────────────────────────────────────────────

    @staticmethod
    def query_p95_latency() -> float | None:
        """
        P95 request latency in milliseconds (5m window).
        Uses the custom CRM request latency histogram.
        """
        query = (
            "histogram_quantile(0.95, "
            f"sum(rate({CRM_LATENCY}_bucket[{QUERY_WINDOW}])) "
            "by (le)) * 1000"
        )
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return round(value, 1)

    @staticmethod
    def query_p99_latency() -> float | None:
        """
        P99 request latency in milliseconds (5m window).
        """
        query = (
            "histogram_quantile(0.99, "
            f"sum(rate({CRM_LATENCY}_bucket[{QUERY_WINDOW}])) "
            "by (le)) * 1000"
        )
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return round(value, 1)

    @staticmethod
    def query_active_requests() -> int:
        """
        Number of currently in-flight Django requests.
        Falls back to 0 if metric unavailable.
        """
        query = "django_http_requests_before_middlewares_total"
        value = PrometheusService._query_single_value(query)
        if value is None:
            # Try alternative metric
            query2 = "sum(django_http_requests_total_by_method_total) - sum(django_http_responses_total_by_status_total)"
            value = PrometheusService._query_single_value(query2)
        return max(0, int(value)) if value is not None else 0

    # ── Endpoint Intelligence ────────────────────────────────────────────

    @staticmethod
    def query_endpoint_intelligence(limit: int = 12) -> dict:
        """
        Fetch the Phase 1 custom metrics once and derive all endpoint panels.
        Returns safe empty collections when Prometheus or the new metrics are unavailable.
        """
        rows = PerformanceService._query_endpoint_rows()
        if not rows:
            empty_diagnostics = {"slowest": [], "fastest": [], "degraded": []}
            return {
                "endpoint_leaderboard": [],
                "busiest_endpoints": [],
                "latency_diagnostics": empty_diagnostics,
                "ajax_endpoints": [],
                "_endpoint_rows": [],
            }

        eligible = [row for row in rows if row["rps_raw"] >= MIN_ENDPOINT_RPS]
        eligible.sort(
            key=lambda row: (
                row["severity_rank"],
                row["p95_latency_ms"],
                row["avg_latency_ms"],
                row["rps_raw"],
            ),
            reverse=True,
        )

        busiest = sorted(eligible, key=lambda row: row["rps_raw"], reverse=True)[:8]
        for index, row in enumerate(busiest, start=1):
            row["rank"] = index

        slowest = sorted(eligible, key=lambda row: row["p95_latency_ms"], reverse=True)[:6]
        fastest = sorted(
            [row for row in eligible if row["rps_raw"] >= MIN_ENDPOINT_RPS],
            key=lambda row: row["avg_latency_ms"],
        )[:6]
        degraded = [
            row
            for row in eligible
            if row["severity"] in {"warning", "danger"}
        ][:8]

        ajax_endpoints = [
            row
            for row in sorted(eligible, key=lambda item: item["rps"], reverse=True)
            if row_is_ajax_like(row)
        ][:8]

        return {
            "endpoint_leaderboard": eligible[:limit],
            "busiest_endpoints": busiest,
            "latency_diagnostics": {
                "slowest": slowest,
                "fastest": fastest,
                "degraded": degraded,
            },
            "ajax_endpoints": ajax_endpoints,
            "_endpoint_rows": eligible,
        }

    @staticmethod
    def query_endpoint_leaderboard() -> list[dict]:
        """
        Returns per-endpoint performance data sorted by avg latency descending.
        """
        return PerformanceService.query_endpoint_intelligence()["endpoint_leaderboard"]

    # ── Request Method Analytics ─────────────────────────────────────────

    @staticmethod
    def query_request_methods() -> list[dict]:
        """
        Returns request volume breakdown by HTTP method (5m rate).
        Each entry: method, rps, pct
        """
        query = (
            "sum by (method) ("
            f"rate({CRM_REQUESTS}[{QUERY_WINDOW}])"
            ")"
        )
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return []

        methods = []
        total_rps = 0.0

        for item in result:
            method = item.get("metric", {}).get("method", "").upper()
            val = item.get("value", [])
            if not method or len(val) < 2:
                continue
            try:
                rps = float(val[1])
            except (TypeError, ValueError):
                continue
            methods.append({"method": method, "rps": rps})
            total_rps += rps

        # Calculate percentages
        for m in methods:
            m["pct"] = round((m["rps"] / total_rps * 100), 1) if total_rps > 0 else 0.0
            m["rps"] = round(m["rps"], 2)

        # Sort by rps descending
        return sorted(methods, key=lambda x: x["rps"], reverse=True)

    # ── Traffic Intelligence ─────────────────────────────────────────────

    @staticmethod
    def query_busiest_endpoints(limit: int = 8) -> list[dict]:
        """
        Returns top N endpoints by request volume (5m rate).
        Each entry: view, method, rps, rank
        """
        return PerformanceService.query_endpoint_intelligence(limit=limit)["busiest_endpoints"][:limit]

    # ── Latency Diagnostics ──────────────────────────────────────────────

    @staticmethod
    def query_latency_diagnostics() -> dict:
        """
        Returns slowest, fastest, and degraded endpoints.
        """
        return PerformanceService.query_endpoint_intelligence()["latency_diagnostics"]

    @staticmethod
    def query_db_intelligence(endpoint_rows: list[dict] | None = None) -> dict:
        """
        Derive ORM/SQL root-cause panels from request-scoped DB metrics.
        """
        endpoint_rows = endpoint_rows if endpoint_rows is not None else PerformanceService._query_endpoint_rows()
        latency_by_key = {
            (row["view"], row["method"]): row
            for row in endpoint_rows
        }
        rows = PerformanceService._query_db_rows(latency_by_key)
        if not rows:
            return {
                "db_bound_routes": [],
                "highest_query_endpoints": [],
                "highest_db_time_endpoints": [],
                "nplus1_suspicions": [],
                "heavy_orm_endpoints": [],
            }

        active = [row for row in rows if row["rps_raw"] >= MIN_ENDPOINT_RPS]
        db_bound = sorted(
            [row for row in active if row["db_ratio_pct"] >= DB_RATIO_WARN or row["severity"] != "normal"],
            key=lambda row: (row["severity_rank"], row["db_ratio_pct"], row["db_time_ms"]),
            reverse=True,
        )[:8]
        highest_query = sorted(
            active,
            key=lambda row: (row["query_count"], row["db_time_ms"]),
            reverse=True,
        )[:8]
        highest_db_time = sorted(
            active,
            key=lambda row: (row["db_time_ms"], row["query_count"]),
            reverse=True,
        )[:8]
        nplus1 = sorted(
            [row for row in active if row["nplus1_rate"] > 0 or row["nplus1_suspected"]],
            key=lambda row: (row["nplus1_rate"], row["query_count"], row["db_ratio_pct"]),
            reverse=True,
        )[:8]
        heavy_orm = sorted(
            [row for row in active if row["heavy_rate"] > 0 or row["query_count"] > DB_QUERY_WARN],
            key=lambda row: (row["heavy_rate"], row["severity_rank"], row["query_count"]),
            reverse=True,
        )[:8]

        return {
            "db_bound_routes": db_bound,
            "highest_query_endpoints": highest_query,
            "highest_db_time_endpoints": highest_db_time,
            "nplus1_suspicions": nplus1,
            "heavy_orm_endpoints": heavy_orm,
        }

    @staticmethod
    def _query_endpoint_rows() -> list[dict]:
        avg_query = (
            f"sum by (view, method) (rate({CRM_LATENCY}_sum[{QUERY_WINDOW}])) / "
            f"sum by (view, method) (rate({CRM_LATENCY}_count[{QUERY_WINDOW}])) * 1000"
        )
        p95_query = (
            "histogram_quantile(0.95, "
            f"sum by (le, view, method) (rate({CRM_LATENCY}_bucket[{QUERY_WINDOW}]))) * 1000"
        )
        rps_query = (
            f"sum by (view, method) (rate({CRM_REQUESTS}[{QUERY_WINDOW}]))"
        )
        error_query = (
            f"sum by (view, method) (rate({CRM_REQUESTS}{{status=~\"4..|5..\"}}[{QUERY_WINDOW}])) / "
            f"sum by (view, method) (rate({CRM_REQUESTS}[{QUERY_WINDOW}])) * 100"
        )

        avg = PerformanceService._query_vector(avg_query)
        p95 = PerformanceService._query_vector(p95_query)
        rps = PerformanceService._query_vector(rps_query)
        errors = PerformanceService._query_vector(error_query)

        keys = set(avg) | set(p95) | set(rps) | set(errors)
        rows = []
        for key in keys:
            view, method = key
            request_rate = rps.get(key, 0.0)
            avg_ms = avg.get(key)
            p95_ms = p95.get(key)
            if avg_ms is None and p95_ms is None and request_rate <= 0:
                continue

            avg_ms = round(avg_ms or 0.0)
            p95_ms = round(p95_ms or 0.0)
            error_pct = round(errors.get(key, 0.0), 1)
            severity = classify_endpoint_severity(avg_ms, p95_ms, error_pct)

            rows.append({
                "view": view,
                "method": method.upper(),
                "avg_latency_ms": avg_ms,
                "p95_latency_ms": p95_ms,
                "rps_raw": request_rate,
                "rps": round(request_rate, 2),
                "error_pct": error_pct,
                "severity": severity,
                "severity_rank": {"danger": 3, "warning": 2, "normal": 1}.get(severity, 0),
                "kind": classify_endpoint_kind(view, method, request_rate),
            })

        return rows

    @staticmethod
    def _query_db_rows(latency_by_key: dict[tuple[str, str], dict]) -> list[dict]:
        query_count_query = (
            f"sum by (view, method) (rate({CRM_DB_QUERIES}_sum[{QUERY_WINDOW}])) / "
            f"sum by (view, method) (rate({CRM_DB_QUERIES}_count[{QUERY_WINDOW}]))"
        )
        db_time_query = (
            f"sum by (view, method) (rate({CRM_DB_DURATION}_sum[{QUERY_WINDOW}])) / "
            f"sum by (view, method) (rate({CRM_DB_DURATION}_count[{QUERY_WINDOW}])) * 1000"
        )
        rps_query = f"sum by (view, method) (rate({CRM_REQUESTS}[{QUERY_WINDOW}]))"
        nplus1_query = f"sum by (view, method) (rate({CRM_NPLUS1}[{QUERY_WINDOW}]))"
        heavy_query = f"sum by (view, method, severity) (rate({CRM_DB_HEAVY}[{QUERY_WINDOW}]))"

        query_counts = PerformanceService._query_vector(query_count_query)
        db_times = PerformanceService._query_vector(db_time_query)
        rps = PerformanceService._query_vector(rps_query)
        nplus1 = PerformanceService._query_vector(nplus1_query)
        heavy = PerformanceService._query_heavy_vector(heavy_query)

        keys = set(query_counts) | set(db_times) | set(rps) | set(nplus1) | set(heavy)
        rows = []
        for key in keys:
            view, method = key
            query_count = round(query_counts.get(key, 0.0), 1)
            db_time_ms = round(db_times.get(key, 0.0))
            latency = latency_by_key.get(key, {})
            avg_latency_ms = latency.get("avg_latency_ms", 0)
            db_ratio_pct = round((db_time_ms / avg_latency_ms * 100), 1) if avg_latency_ms else 0.0
            severity = classify_db_endpoint_severity(query_count, db_time_ms, db_ratio_pct)
            nplus1_rate = round(nplus1.get(key, 0.0), 3)
            heavy_rate = round(heavy.get(key, {}).get("total", 0.0), 3)

            rows.append({
                "view": view,
                "method": method.upper(),
                "query_count": query_count,
                "db_time_ms": db_time_ms,
                "avg_latency_ms": avg_latency_ms,
                "p95_latency_ms": latency.get("p95_latency_ms", 0),
                "rps_raw": rps.get(key, latency.get("rps_raw", 0.0)),
                "rps": round(rps.get(key, latency.get("rps_raw", 0.0)), 2),
                "db_ratio_pct": db_ratio_pct,
                "severity": severity,
                "severity_rank": {"danger": 3, "warning": 2, "normal": 1}.get(severity, 0),
                "nplus1_rate": nplus1_rate,
                "nplus1_suspected": query_count > DB_QUERY_WARN and db_ratio_pct >= DB_RATIO_WARN,
                "heavy_rate": heavy_rate,
                "heavy_warning_rate": round(heavy.get(key, {}).get("warning", 0.0), 3),
                "heavy_danger_rate": round(heavy.get(key, {}).get("danger", 0.0), 3),
            })

        return rows

    @staticmethod
    def _query_vector(query: str) -> dict[tuple[str, str], float]:
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return {}

        values = {}
        for item in result:
            metric = item.get("metric", {})
            raw = item.get("value", [])
            view = metric.get("view")
            method = metric.get("method")
            if not view or not method or len(raw) < 2:
                continue
            try:
                value = float(raw[1])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value):
                continue
            values[(view, method)] = value
        return values

    @staticmethod
    def _query_heavy_vector(query: str) -> dict[tuple[str, str], dict]:
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return {}

        values = {}
        for item in result:
            metric = item.get("metric", {})
            raw = item.get("value", [])
            view = metric.get("view")
            method = metric.get("method")
            severity = metric.get("severity", "unknown")
            if not view or not method or len(raw) < 2:
                continue
            try:
                value = float(raw[1])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value):
                continue
            key = (view, method)
            values.setdefault(key, {"total": 0.0})
            values[key][severity] = value
            values[key]["total"] += value
        return values


def classify_endpoint_severity(avg_ms: float, p95_ms: float, error_pct: float) -> str:
    if error_pct >= 5 or p95_ms >= 3000 or avg_ms >= 1500:
        return "danger"
    if error_pct >= 1 or p95_ms >= 1000 or avg_ms >= 700:
        return "warning"
    return "normal"


def classify_endpoint_kind(view: str, method: str, rps: float) -> str:
    view_l = (view or "").lower()
    method = (method or "").upper()
    api_terms = ("api", "ajax", "json", "fetch", "search", "filter", "autocomplete")
    polling_terms = ("poll", "status", "heartbeat", "notifications", "unread", "count")

    if any(term in view_l for term in polling_terms) and rps >= 0.1:
        return "polling"
    if method != "GET":
        return "ajax/api"
    if any(term in view_l for term in api_terms):
        return "ajax/api"
    if rps >= 0.5:
        return "high-frequency"
    return "page"


def row_is_ajax_like(row: dict) -> bool:
    return row.get("kind") in {"ajax/api", "polling", "high-frequency"}


def classify_db_endpoint_severity(query_count: float, db_time_ms: float, db_ratio_pct: float) -> str:
    if query_count > DB_QUERY_DANGER or db_time_ms > DB_DURATION_DANGER_MS or db_ratio_pct > DB_RATIO_DANGER:
        return "danger"
    if query_count > DB_QUERY_WARN or db_time_ms > DB_DURATION_WARN_MS or db_ratio_pct > DB_RATIO_WARN:
        return "warning"
    return "normal"
