"""
Errors Service — Prometheus-backed HTTP error diagnostics layer.

Provides safe PromQL queries for the Errors Intelligence dashboard.
All methods return safe defaults on empty metrics or Prometheus errors.

Metric source: django-prometheus
  django_http_responses_total_by_status_total{status}
  django_http_responses_total_by_status_view_method_total{status, view, method}
  django_http_requests_total_by_method_total{method}
  django_http_requests_total_by_view_transport_method_total{view, method, transport}

Note: CSRF / auth anomaly metrics are not exposed by django-prometheus by default.
WebSocket failure metrics depend on daphne/channels instrumentation.
Both are handled with graceful notices in the dashboard.
"""

from observability.services.prometheus_service import PrometheusService


class ErrorsService:

    # ── Health Strip ─────────────────────────────────────────────────────

    @staticmethod
    def query_total_error_rate() -> float:
        """Total 4xx + 5xx errors per second (5m rate)."""
        query = 'sum(rate(django_http_responses_total_by_status_total{status=~"4..|5.."}[5m]))'
        value = PrometheusService._query_single_value(query)
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_4xx_rate() -> float:
        """4xx client error rate per second (5m rate)."""
        query = 'sum(rate(django_http_responses_total_by_status_total{status=~"4.."}[5m]))'
        value = PrometheusService._query_single_value(query)
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_5xx_rate() -> float:
        """5xx server error rate per second (5m rate)."""
        query = 'sum(rate(django_http_responses_total_by_status_total{status=~"5.."}[5m]))'
        value = PrometheusService._query_single_value(query)
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_error_percentage() -> float:
        """Percentage of all requests that resulted in 4xx or 5xx (5m window)."""
        query = (
            'sum(rate(django_http_responses_total_by_status_total{status=~"4..|5.."}[5m])) / '
            'sum(rate(django_http_responses_total_by_status_total[5m])) * 100'
        )
        value = PrometheusService._query_single_value(query)
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_top_failing_endpoint() -> str:
        """Returns the view name of the single highest error-rate endpoint (5m)."""
        query = (
            'topk(1, sum by (view) ('
            'rate(django_http_responses_total_by_status_view_method_total{status=~"4..|5.."}[5m])'
            '))'
        )
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return "--"
        view = result[0].get("metric", {}).get("view", "--")
        return view or "--"

    # ── Status-code breakdown ────────────────────────────────────────────

    @staticmethod
    def query_status_rate(status_pattern: str) -> float:
        """
        Returns error rate per second for a specific status pattern (5m rate).
        status_pattern examples: "404", "403", "500", "502|504"
        """
        query = (
            f'sum(rate(django_http_responses_total_by_status_total{{status=~"{status_pattern}"}}[5m]))'
        )
        value = PrometheusService._query_single_value(query)
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_status_breakdown() -> dict:
        """
        Returns per-status-code rates for the key error codes.
        Returns: { "404": float, "403": float, "500": float, "502": float, "504": float, "other_4xx": float }
        """
        codes = {
            "404": "404",
            "403": "403",
            "500": "500",
            "502": "502",
            "504": "504",
        }
        breakdown = {}
        for key, pattern in codes.items():
            breakdown[key] = ErrorsService.query_status_rate(pattern)

        # Other 4xx = total 4xx minus known ones
        total_4xx = ErrorsService.query_4xx_rate()
        known_4xx = breakdown["404"] + breakdown["403"]
        breakdown["other_4xx"] = max(round(total_4xx - known_4xx, 2), 0.0)

        return breakdown

    # ── Endpoint failure intelligence ────────────────────────────────────

    @staticmethod
    def query_failing_endpoints(limit: int = 15) -> list[dict]:
        """
        Returns top N endpoints by error rate, with per-status breakdown.
        Each entry: { view, method, status, errors_per_sec, severity }
        Sorted by errors_per_sec descending.
        """
        query = (
            f'topk({limit}, '
            'rate(django_http_responses_total_by_status_view_method_total'
            '{status=~"4..|5.."}[5m]))'
        )
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return []

        # Aggregate total request rate per view for percentage calculation
        total_rps_map = ErrorsService._query_view_total_rps()

        endpoints = []
        for item in result:
            metric = item.get("metric", {})
            val = item.get("value", [])
            if len(val) < 2:
                continue
            try:
                rate = round(float(val[1]), 3)
            except (TypeError, ValueError):
                continue

            view   = metric.get("view", "unknown")
            method = metric.get("method", "GET").upper()
            status = metric.get("status", "???")

            total = total_rps_map.get(view, 0.0)
            pct = round((rate / total * 100), 1) if total > 0 else 0.0

            endpoints.append({
                "view":           view,
                "method":         method,
                "status":         status,
                "errors_per_sec": rate,
                "pct":            pct,
                "severity":       ErrorsService.classify_endpoint_sev(status, rate),
            })

        return sorted(endpoints, key=lambda x: x["errors_per_sec"], reverse=True)

    @staticmethod
    def _query_view_total_rps() -> dict[str, float]:
        """Helper: returns total RPS per view (5m rate) as a dict."""
        query = (
            "sum by (view) ("
            "rate(django_http_requests_total_by_view_transport_method_total[5m])"
            ")"
        )
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return {}
        rps_map: dict[str, float] = {}
        for item in result:
            view = item.get("metric", {}).get("view", "")
            val  = item.get("value", [])
            if view and len(val) > 1:
                try:
                    rps_map[view] = float(val[1])
                except (TypeError, ValueError):
                    pass
        return rps_map

    # ── Incident diagnostics ─────────────────────────────────────────────

    @staticmethod
    def query_noisy_endpoints(limit: int = 8) -> list[dict]:
        """
        Top endpoints by total error volume (all 4xx+5xx combined), 5m rate.
        Each entry: { view, errors_per_sec, rank }
        """
        query = (
            f'topk({limit}, sum by (view) ('
            'rate(django_http_responses_total_by_status_view_method_total'
            '{status=~"4..|5.."}[5m])'
            '))'
        )
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return []

        endpoints = []
        for item in result:
            view = item.get("metric", {}).get("view", "unknown")
            val  = item.get("value", [])
            if len(val) < 2:
                continue
            try:
                rate = round(float(val[1]), 3)
            except (TypeError, ValueError):
                continue
            endpoints.append({"view": view, "errors_per_sec": rate})

        endpoints = sorted(endpoints, key=lambda x: x["errors_per_sec"], reverse=True)
        for i, ep in enumerate(endpoints):
            ep["rank"] = i + 1
        return endpoints

    @staticmethod
    def query_500_routes(limit: int = 8) -> list[dict]:
        """
        Top endpoints generating 500 errors (5m rate).
        Each entry: { view, method, errors_per_sec }
        """
        query = (
            f'topk({limit}, sum by (view, method) ('
            'rate(django_http_responses_total_by_status_view_method_total'
            '{status="500"}[5m])'
            '))'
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
                "view":           metric.get("view", "unknown"),
                "method":         metric.get("method", "GET").upper(),
                "errors_per_sec": rate,
            })

        return sorted(routes, key=lambda x: x["errors_per_sec"], reverse=True)

    @staticmethod
    def query_403_routes(limit: int = 8) -> list[dict]:
        """
        Top endpoints generating 403 auth failures (5m rate).
        Each entry: { view, method, errors_per_sec }
        """
        query = (
            f'topk({limit}, sum by (view, method) ('
            'rate(django_http_responses_total_by_status_view_method_total'
            '{status="403"}[5m])'
            '))'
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
                "view":           metric.get("view", "unknown"),
                "method":         metric.get("method", "GET").upper(),
                "errors_per_sec": rate,
            })

        return sorted(routes, key=lambda x: x["errors_per_sec"], reverse=True)

    @staticmethod
    def query_404_routes(limit: int = 8) -> list[dict]:
        """
        Top endpoints generating 404 not-found errors (5m rate).
        Each entry: { view, method, errors_per_sec }
        """
        query = (
            f'topk({limit}, sum by (view, method) ('
            'rate(django_http_responses_total_by_status_view_method_total'
            '{status="404"}[5m])'
            '))'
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
                "view":           metric.get("view", "unknown"),
                "method":         metric.get("method", "GET").upper(),
                "errors_per_sec": rate,
            })

        return sorted(routes, key=lambda x: x["errors_per_sec"], reverse=True)

    # ── Recurring incident count ─────────────────────────────────────────

    @staticmethod
    def query_recurring_incident_count() -> int:
        """
        Count of distinct view+status combinations with non-zero error rate (5m).
        Proxy for 'how many distinct recurring failure routes exist'.
        """
        query = (
            'count(rate(django_http_responses_total_by_status_view_method_total'
            '{status=~"5.."}[5m]) > 0)'
        )
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 0

    # ── Severity classifiers ─────────────────────────────────────────────

    @staticmethod
    def classify_total_error_sev(rate: float) -> str:
        if rate > 2.0:
            return "danger"
        if rate > 0.5:
            return "warning"
        return "normal"

    @staticmethod
    def classify_5xx_sev(rate: float) -> str:
        if rate > 2.0:
            return "danger"
        if rate > 0.5:
            return "warning"
        return "normal"

    @staticmethod
    def classify_4xx_sev(rate: float) -> str:
        if rate > 5.0:
            return "danger"
        if rate > 1.0:
            return "warning"
        return "normal"

    @staticmethod
    def classify_error_pct_sev(pct: float) -> str:
        if pct > 8.0:
            return "danger"
        if pct > 3.0:
            return "warning"
        return "normal"

    @staticmethod
    def classify_404_sev(rate: float) -> str:
        if rate > 2.0:
            return "warning"
        return "normal"

    @staticmethod
    def classify_403_sev(rate: float) -> str:
        if rate > 1.0:
            return "danger"
        if rate > 0.1:
            return "warning"
        return "normal"

    @staticmethod
    def classify_500_sev(rate: float) -> str:
        if rate > 0.5:
            return "danger"
        if rate > 0:
            return "warning"
        return "normal"

    @staticmethod
    def classify_endpoint_sev(status: str, rate: float) -> str:
        """Classify a single endpoint+status row."""
        if status.startswith("5"):
            return ErrorsService.classify_500_sev(rate)
        if status == "403":
            return ErrorsService.classify_403_sev(rate)
        if status == "404":
            return ErrorsService.classify_404_sev(rate)
        # other 4xx
        if rate > 1.0:
            return "warning"
        return "normal"
