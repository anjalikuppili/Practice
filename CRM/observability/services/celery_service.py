"""
Celery Service — Prometheus-backed Celery operational data layer.

Provides safe PromQL queries for the Celery Intelligence dashboard.
All methods return safe defaults on empty metrics or Prometheus errors.
Only uses metrics verified to exist in the celery-exporter metric set.

Metric reference (celery-exporter / celery_prometheus_exporter):
  celery_workers                          — gauge: online workers
  celery_queue_length{queue_name}         — gauge: tasks waiting per queue
  celery_tasks_total{state,name,queue}    — counter: tasks by state
  celery_task_runtime_seconds{name}       — histogram: task execution time
  celery_active_tasks                     — gauge: currently executing tasks
  celery_reserved_tasks                   — gauge: tasks reserved by workers
  celery_scheduled_tasks                  — gauge: ETA/countdown tasks
"""

from observability.services.prometheus_service import PrometheusService


class CeleryService:

    # ── Already-used by system_status (preserved exactly) ────────────────

    @staticmethod
    def query_workers_online() -> int:
        """Returns number of active Celery workers."""
        query = "sum(celery_workers)"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 0

    @staticmethod
    def query_queue_backlog() -> int:
        """Returns total number of pending tasks across all queues."""
        query = "sum(celery_queue_length)"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 0

    @staticmethod
    def query_task_throughput() -> float:
        """Returns successful tasks processed per second (1m rate)."""
        query = 'sum(rate(celery_tasks_total{state="SUCCESS"}[1m]))'
        value = PrometheusService._query_single_value(query)
        return round(float(value), 2) if value is not None else 0.0

    @staticmethod
    def query_failed_tasks() -> float:
        """Returns rate of failed tasks per second (5m rate)."""
        query = 'sum(rate(celery_tasks_total{state="FAILURE"}[5m]))'
        value = PrometheusService._query_single_value(query)
        return round(float(value), 2) if value is not None else 0.0

    # ── Extended metrics for Celery Intelligence dashboard ───────────────

    @staticmethod
    def query_retry_rate() -> float:
        """Returns rate of retried tasks per second (5m rate)."""
        query = 'sum(rate(celery_tasks_total{state="RETRY"}[5m]))'
        value = PrometheusService._query_single_value(query)
        return round(float(value), 2) if value is not None else 0.0

    @staticmethod
    def query_avg_task_runtime() -> float | None:
        """
        Returns average task runtime in seconds (5m window).
        Uses histogram_quantile over celery_task_runtime_seconds.
        Falls back to sum/count if histogram unavailable.
        """
        # Try histogram mean first
        query = (
            "sum(rate(celery_task_runtime_seconds_sum[5m])) / "
            "sum(rate(celery_task_runtime_seconds_count[5m]))"
        )
        value = PrometheusService._query_single_value(query)
        if value is not None:
            return round(value, 2)
        return None

    @staticmethod
    def query_p95_task_runtime() -> float | None:
        """P95 task runtime in seconds (5m window)."""
        query = (
            "histogram_quantile(0.95, "
            "sum(rate(celery_task_runtime_seconds_bucket[5m])) by (le))"
        )
        value = PrometheusService._query_single_value(query)
        return round(value, 2) if value is not None else None

    @staticmethod
    def query_active_tasks() -> int:
        """Returns number of tasks currently being executed by workers."""
        query = "sum(celery_active_tasks)"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 0

    @staticmethod
    def query_reserved_tasks() -> int:
        """Returns number of tasks reserved (fetched but not yet executing)."""
        query = "sum(celery_reserved_tasks)"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 0

    @staticmethod
    def query_scheduled_tasks() -> int:
        """Returns number of tasks scheduled with ETA or countdown."""
        query = "sum(celery_scheduled_tasks)"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 0

    @staticmethod
    def query_queue_lengths() -> list[dict]:
        """
        Returns per-queue task counts, sorted by length descending.
        Each entry: { queue_name, length }
        """
        result = PrometheusService.query("celery_queue_length")
        if not result or isinstance(result, dict):
            return []

        queues = []
        for item in result:
            queue_name = item.get("metric", {}).get("queue_name", "default")
            val = item.get("value", [])
            if len(val) < 2:
                continue
            try:
                length = int(float(val[1]))
            except (TypeError, ValueError):
                continue
            queues.append({"queue_name": queue_name, "length": length})

        return sorted(queues, key=lambda x: x["length"], reverse=True)

    @staticmethod
    def query_task_success_rate() -> float | None:
        """
        Returns task success rate as a percentage (5m window).
        success / (success + failure + retry) * 100
        """
        success_q = 'sum(rate(celery_tasks_total{state="SUCCESS"}[5m]))'
        failure_q = 'sum(rate(celery_tasks_total{state="FAILURE"}[5m]))'
        retry_q   = 'sum(rate(celery_tasks_total{state="RETRY"}[5m]))'

        success = PrometheusService._query_single_value(success_q) or 0.0
        failure = PrometheusService._query_single_value(failure_q) or 0.0
        retry   = PrometheusService._query_single_value(retry_q)   or 0.0

        total = success + failure + retry
        if total == 0:
            return None
        return round((success / total) * 100, 1)

    @staticmethod
    def query_worker_list() -> list[dict]:
        """
        Returns per-worker data from celery_workers metric.
        Each entry: { worker, status, active_tasks }
        Note: label availability depends on exporter version.
        """
        result = PrometheusService.query("celery_workers")
        if not result or isinstance(result, dict):
            return []

        workers = []
        for item in result:
            metric = item.get("metric", {})
            val = item.get("value", [])
            worker_name = (
                metric.get("hostname")
                or metric.get("worker")
                or metric.get("instance")
                or "worker"
            )
            if len(val) < 2:
                continue
            try:
                online = int(float(val[1]))
            except (TypeError, ValueError):
                continue
            workers.append({
                "name": worker_name,
                "online": online,
                "status": "online" if online else "offline",
            })

        return workers

    # ── Severity Classifiers ─────────────────────────────────────────────

    @staticmethod
    def classify_workers_sev(count: int) -> str:
        if count == 0:
            return "danger"
        return "normal"

    @staticmethod
    def classify_backlog_sev(backlog: int) -> str:
        if backlog > 100:
            return "danger"
        if backlog > 20:
            return "warning"
        return "normal"

    @staticmethod
    def classify_failed_sev(rate: float) -> str:
        if rate > 2.0:
            return "danger"
        if rate > 0.5:
            return "warning"
        return "normal"

    @staticmethod
    def classify_retry_sev(retry_rate: float, failed_rate: float) -> str:
        """Retry storm: retries exceed failures."""
        if retry_rate > 2.0:
            return "danger"
        if retry_rate > 0 and retry_rate >= failed_rate:
            return "warning"
        return "normal"

    @staticmethod
    def classify_runtime_sev(avg_seconds: float | None) -> str:
        if avg_seconds is None:
            return "none"
        if avg_seconds > 15:
            return "danger"
        if avg_seconds > 5:
            return "warning"
        return "normal"

    @staticmethod
    def classify_queue_sev(length: int) -> str:
        if length > 100:
            return "danger"
        if length > 20:
            return "warning"
        return "normal"
