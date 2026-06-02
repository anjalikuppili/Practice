"""
Redis Service — Prometheus-backed Redis operational data layer.

Provides safe PromQL queries for the Redis Intelligence dashboard.
All methods return safe defaults on empty metrics or Prometheus errors.
Only uses metrics verified to exist in the redis_exporter metric set.
"""

from observability.services.prometheus_service import PrometheusService


class RedisService:

    # ── Health Strip ─────────────────────────────────────────────────────

    @staticmethod
    def query_memory_used_mb() -> float | None:
        """Redis memory used in MB (redis_memory_used_bytes)."""
        value = PrometheusService._query_single_value("redis_memory_used_bytes")
        if value is None:
            return None
        return round(value / (1024 * 1024), 1)

    @staticmethod
    def query_memory_max_mb() -> float | None:
        """Redis maxmemory config in MB. Returns None if maxmemory is 0 (unlimited)."""
        value = PrometheusService._query_single_value("redis_config_maxmemory")
        if value is None or value == 0:
            return None
        return round(value / (1024 * 1024), 1)

    @staticmethod
    def query_memory_used_pct() -> float | None:
        """
        Redis memory utilisation as a percentage of maxmemory.
        Returns None when maxmemory is unlimited (0).
        """
        query = (
            "redis_memory_used_bytes / redis_config_maxmemory * 100"
        )
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return round(min(value, 100.0), 1)

    @staticmethod
    def query_hit_rate() -> float | None:
        """Cache hit rate percentage (1m rate window)."""
        query = (
            "(rate(redis_keyspace_hits_total[1m]) / "
            "(rate(redis_keyspace_hits_total[1m]) + rate(redis_keyspace_misses_total[1m]))) * 100"
        )
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return round(value, 1)

    @staticmethod
    def query_connected_clients() -> int:
        """Number of currently connected Redis clients."""
        value = PrometheusService._query_single_value("redis_connected_clients")
        return int(value) if value is not None else 0

    @staticmethod
    def query_blocked_clients() -> int:
        """Number of clients blocked on a blocking command (BLPOP, BRPOP, etc.)."""
        value = PrometheusService._query_single_value("redis_blocked_clients")
        return int(value) if value is not None else 0

    @staticmethod
    def query_ops_per_sec() -> float:
        """Instantaneous operations per second (redis_instantaneous_ops_per_sec)."""
        value = PrometheusService._query_single_value(
            "redis_instantaneous_ops_per_sec"
        )
        if value is None:
            # Fallback: derive from total commands rate
            value = PrometheusService._query_single_value(
                "rate(redis_commands_processed_total[1m])"
            )
        return round(value, 1) if value is not None else 0.0

    @staticmethod
    def query_evictions_per_sec() -> float:
        """Key eviction rate per second (1m rate)."""
        value = PrometheusService._query_single_value(
            "rate(redis_evicted_keys_total[1m])"
        )
        return round(value, 2) if value is not None else 0.0

    # ── Cache Effectiveness ──────────────────────────────────────────────

    @staticmethod
    def query_hits_total_rate() -> float:
        """Cache hits per second (1m rate)."""
        value = PrometheusService._query_single_value(
            "rate(redis_keyspace_hits_total[1m])"
        )
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_misses_total_rate() -> float:
        """Cache misses per second (1m rate)."""
        value = PrometheusService._query_single_value(
            "rate(redis_keyspace_misses_total[1m])"
        )
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_expired_keys_rate() -> float:
        """Key expiration rate per second (1m rate)."""
        value = PrometheusService._query_single_value(
            "rate(redis_expired_keys_total[1m])"
        )
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_keyspace_size() -> int:
        """Total number of keys across all databases."""
        query = "sum(redis_db_keys)"
        value = PrometheusService._query_single_value(query)
        return int(value) if value is not None else 0

    # ── Pressure & Saturation ────────────────────────────────────────────

    @staticmethod
    def query_fragmentation_ratio() -> float | None:
        """
        Memory fragmentation ratio (used_memory_rss / used_memory).
        Healthy: 1.0–1.5. High (>1.5) = fragmentation. Low (<1.0) = swapping.
        """
        query = "redis_mem_fragmentation_ratio"
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return round(value, 2)

    @staticmethod
    def query_memory_rss_mb() -> float | None:
        """RSS memory as reported by the OS, in MB."""
        value = PrometheusService._query_single_value("redis_memory_used_rss_bytes")
        if value is None:
            return None
        return round(value / (1024 * 1024), 1)

    @staticmethod
    def query_rejected_connections() -> float:
        """Rate of rejected connections per second (1m rate)."""
        value = PrometheusService._query_single_value(
            "rate(redis_rejected_connections_total[1m])"
        )
        return round(value, 2) if value is not None else 0.0

    @staticmethod
    def query_total_commands_rate() -> float:
        """Total Redis commands processed per second (1m rate)."""
        value = PrometheusService._query_single_value(
            "rate(redis_commands_processed_total[1m])"
        )
        return round(value, 1) if value is not None else 0.0

    # ── Broker & Realtime Activity ───────────────────────────────────────

    @staticmethod
    def query_pubsub_channels() -> int:
        """Number of active pub/sub channels."""
        value = PrometheusService._query_single_value("redis_pubsub_channels")
        return int(value) if value is not None else 0

    @staticmethod
    def query_pubsub_patterns() -> int:
        """Number of active pub/sub pattern subscriptions."""
        value = PrometheusService._query_single_value("redis_pubsub_patterns")
        return int(value) if value is not None else 0

    @staticmethod
    def query_connected_replicas() -> int:
        """Number of connected replica instances."""
        value = PrometheusService._query_single_value("redis_connected_slaves")
        return int(value) if value is not None else 0

    # ── Stability Signals ────────────────────────────────────────────────

    @staticmethod
    def query_rdb_last_save_age_seconds() -> int | None:
        """
        Seconds since last successful RDB save.
        Returns None if metric unavailable.
        """
        value = PrometheusService._query_single_value(
            "time() - redis_rdb_last_save_timestamp_seconds"
        )
        if value is None:
            return None
        return max(0, int(value))

    @staticmethod
    def query_aof_enabled() -> bool:
        """Whether AOF persistence is enabled."""
        value = PrometheusService._query_single_value("redis_aof_enabled")
        return bool(value) if value is not None else False

    @staticmethod
    def query_uptime_seconds() -> int:
        """Redis server uptime in seconds."""
        value = PrometheusService._query_single_value("redis_uptime_in_seconds")
        return int(value) if value is not None else 0

    # ── Severity Helpers ─────────────────────────────────────────────────

    @staticmethod
    def classify_memory_sev(used_pct: float | None) -> str:
        if used_pct is None:
            return "none"
        if used_pct > 90:
            return "danger"
        if used_pct > 75:
            return "warning"
        return "normal"

    @staticmethod
    def classify_hit_rate_sev(hit_rate: float | None) -> str:
        if hit_rate is None:
            return "none"
        if hit_rate < 20:
            return "danger"
        if hit_rate < 50:
            return "warning"
        return "normal"

    @staticmethod
    def classify_clients_sev(clients: int) -> str:
        if clients > 500:
            return "danger"
        if clients > 100:
            return "warning"
        return "normal"

    @staticmethod
    def classify_blocked_sev(blocked: int) -> str:
        if blocked > 10:
            return "danger"
        if blocked > 0:
            return "warning"
        return "normal"

    @staticmethod
    def classify_evictions_sev(evictions_per_sec: float) -> str:
        if evictions_per_sec > 1.0:
            return "danger"
        if evictions_per_sec > 0:
            return "warning"
        return "normal"

    @staticmethod
    def classify_fragmentation_sev(ratio: float | None) -> str:
        if ratio is None:
            return "none"
        if ratio > 2.0 or ratio < 0.9:
            return "danger"
        if ratio > 1.5:
            return "warning"
        return "normal"

    @staticmethod
    def classify_rejected_sev(rejected_per_sec: float) -> str:
        if rejected_per_sec > 0.1:
            return "danger"
        if rejected_per_sec > 0:
            return "warning"
        return "normal"
