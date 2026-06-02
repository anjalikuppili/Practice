"""
Database Service — Prometheus-backed MySQL operational data layer.

All methods return None when the mysqld_exporter is unreachable or the
metric is unavailable. Callers must handle None explicitly — do NOT
silently treat None as 0, as that produces misleading "healthy zero" displays.

Exception: query_max_connections() returns 200 as a safe structural default
because it is used as a denominator in connection pressure calculations.
"""

from observability.services.prometheus_service import PrometheusService
from observability.services.telemetry_utils import classify_exporter_availability


class DatabaseService:

    @staticmethod
    def query_uptime() -> float | None:
        """
        Returns MySQL uptime in seconds, or None if mysqld_exporter is down.
        Callers must NOT default this to 0 — 0 uptime is a real state (just restarted).
        """
        query = "mysql_global_status_uptime"
        value = PrometheusService._query_single_value(query)
        return value  # None if unavailable

    @staticmethod
    def query_active_connections() -> int | None:
        """Returns number of currently open connections, or None if unavailable."""
        query = "mysql_global_status_threads_connected"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else None

    @staticmethod
    def query_max_connections() -> int:
        """
        Returns max allowed connections.
        Returns 200 as a safe structural default when unavailable — this value
        is used as a denominator, so None would cause division errors.
        """
        query = "mysql_global_variables_max_connections"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 200

    @staticmethod
    def query_queries_per_second() -> float | None:
        """Returns total queries per second (1m rate), or None if unavailable."""
        query = "rate(mysql_global_status_queries[1m])"
        value = PrometheusService._query_single_value(query)
        return round(value, 1) if value is not None else None

    @staticmethod
    def query_slow_queries() -> float | None:
        """Returns rate of slow queries (1m rate), or None if unavailable."""
        query = "rate(mysql_global_status_slow_queries[1m])"
        value = PrometheusService._query_single_value(query)
        return round(value, 2) if value is not None else None

    @staticmethod
    def query_innodb_buffer_usage() -> float | None:
        """Returns InnoDB buffer pool usage percentage, or None if unavailable."""
        query = (
            "(mysql_global_status_innodb_buffer_pool_pages_data / "
            "mysql_global_status_innodb_buffer_pool_pages_total) * 100"
        )
        value = PrometheusService._query_single_value(query)
        return round(value, 1) if value is not None else None

    @staticmethod
    def query_innodb_buffer_read_hits() -> float | None:
        """
        Returns InnoDB buffer pool read hit ratio percentage, or None if unavailable.
        Note: returns None (not 100.0) when unavailable — 100% hit rate when the
        exporter is down would be a misleading "healthy" display.
        """
        query = (
            "rate(mysql_global_status_innodb_buffer_pool_read_requests[1m]) / "
            "(rate(mysql_global_status_innodb_buffer_pool_read_requests[1m]) + "
            "rate(mysql_global_status_innodb_buffer_pool_reads[1m])) * 100"
        )
        value = PrometheusService._query_single_value(query)
        return round(value, 1) if value is not None else None

    @staticmethod
    def check_availability() -> str:
        """
        Check mysqld_exporter availability by probing key metrics.
        Returns: "available" | "degraded" | "unavailable"
        """
        metrics = {
            "uptime":       DatabaseService.query_uptime(),
            "connections":  DatabaseService.query_active_connections(),
            "qps":          DatabaseService.query_queries_per_second(),
        }
        return classify_exporter_availability(
            metrics,
            required_keys=["uptime", "connections", "qps"],
        )
