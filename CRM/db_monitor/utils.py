import json
import logging
import time

import psutil
from django.db import connection

from .redis_client import get_redis_client

logger = logging.getLogger(__name__)

METRICS_KEY = "db_metrics_history"
MAX_HISTORY = 50

CONN_WARNING = 80
CONN_CRITICAL = 120
RUNNING_WARN = 20

RECENT_REQUESTS_KEY = "recent_requests"
REQUEST_TIMESTAMPS_KEY = "rps_timestamps"
RECENT_REQUEST_LIMIT = 15
REQUEST_WINDOW_SECONDS = 10


_last_cpu = 0


def _fetch_status_var(cursor, variable: str) -> int:
    """SHOW STATUS LIKE '<variable>' -> int value, 0 on miss."""
    cursor.execute("SHOW STATUS LIKE %s", [variable])
    row = cursor.fetchone()
    try:
        return int(row[1]) if row else 0
    except (TypeError, ValueError):
        return 0


def _normalize_request_entry(entry):
    if not isinstance(entry, dict):
        return None

    try:
        return {
            "method": str(entry.get("method", "")),
            "path": str(entry.get("path", "")),
            "time": round(float(entry.get("time", 0)), 3),
            "status": int(entry.get("status", 0)),
        }
    except (TypeError, ValueError):
        return None


def collect_metrics() -> dict:
    """
    Read-only MySQL status snapshot.
    Returns a dict safe to JSON-serialize.
    """
    try:
        with connection.cursor() as cursor:
            threads_connected = _fetch_status_var(cursor, "Threads_connected")
            threads_running = _fetch_status_var(cursor, "Threads_running")
            slow_queries = _fetch_status_var(cursor, "Slow_queries")
            uptime = _fetch_status_var(cursor, "Uptime")

            cursor.execute("SHOW VARIABLES LIKE 'max_connections'")
            max_conn = int(cursor.fetchone()[1])

        return {
            "threads_connected": threads_connected,
            "threads_running": threads_running,
            "slow_queries": slow_queries,
            "uptime": uptime,
            "timestamp": time.time(),
            "error": None,
            "max_connections": max_conn,
            "connection_usage_percent": (threads_connected / max_conn) * 100 if max_conn else 0,
        }

    except Exception as exc:
        logger.error("[db_monitor] collect_metrics error: %s", exc)
        return {
            "threads_connected": 0,
            "threads_running": 0,
            "slow_queries": 0,
            "uptime": 0,
            "timestamp": time.time(),
            "error": str(exc),
        }


def get_processlist() -> list[dict]:
    """
    Returns top-10 non-Sleep processes.
    INFO column is truncated to 120 chars for safety.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    ID,
                    USER,
                    HOST,
                    COALESCE(DB, '') AS DB,
                    COMMAND,
                    TIME,
                    COALESCE(STATE, '') AS STATE,
                    LEFT(COALESCE(INFO, ''), 120) AS INFO
                FROM information_schema.PROCESSLIST
                WHERE COMMAND != 'Sleep'
                ORDER BY TIME DESC
                LIMIT 10
                """
            )
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()

        return [dict(zip(columns, row)) for row in rows]

    except Exception as exc:
        logger.error("[db_monitor] get_processlist error: %s", exc)
        return []


def analyze_alerts(metrics: dict) -> list[str]:
    """
    Returns a list of human-readable alert strings.
    Empty list means all clear.
    """
    alerts = []
    conns = metrics.get("threads_connected", 0)
    running = metrics.get("threads_running", 0)

    if conns > CONN_CRITICAL:
        alerts.append(f"Critical: Crash risk! Active connections = {conns} (limit >{CONN_CRITICAL})")
    elif conns > CONN_WARNING:
        alerts.append(f"Warning: High DB connections = {conns} (>{CONN_WARNING})")

    if running > RUNNING_WARN:
        alerts.append(f"Warning: Too many active queries = {running} (>{RUNNING_WARN})")

    if metrics.get("error"):
        alerts.append(f"DB Error: {metrics['error']}")

    return alerts


def store_metrics_in_redis(metrics: dict) -> None:
    """Push latest metrics to Redis list capped at MAX_HISTORY."""
    try:
        redis_client = get_redis_client()
        redis_client.lpush(METRICS_KEY, json.dumps(metrics))
        redis_client.ltrim(METRICS_KEY, 0, MAX_HISTORY - 1)
    except Exception as exc:
        logger.warning("[db_monitor] Redis store error: %s", exc)


def get_metrics_history() -> list[dict]:
    """
    Fetch stored history from Redis.
    Returns list oldest-first suitable for chart x-axis.
    """
    try:
        redis_client = get_redis_client()
        raw = redis_client.lrange(METRICS_KEY, 0, -1)
        history = [json.loads(item) for item in raw]
        history.reverse()
        return history
    except Exception as exc:
        logger.warning("[db_monitor] Redis history error: %s", exc)
        return []


def get_connection_stats():
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COMMAND, COUNT(*)
                FROM information_schema.PROCESSLIST
                GROUP BY COMMAND
                """
            )
            rows = cursor.fetchall()

        return {row[0]: row[1] for row in rows}

    except Exception:
        return {}


def get_top_hosts():
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT SUBSTRING_INDEX(HOST, ':', 1) AS host, COUNT(*) AS cnt
                FROM information_schema.PROCESSLIST
                GROUP BY host
                ORDER BY cnt DESC
                LIMIT 5
                """
            )
            rows = cursor.fetchall()

        return [{"host": row[0], "count": row[1]} for row in rows]

    except Exception:
        return []


def get_system_metrics():
    global _last_cpu

    try:
        cpu = psutil.cpu_percent(interval=None)
        if cpu == 0:
            cpu = _last_cpu
        else:
            _last_cpu = cpu

        return {
            "cpu_percent": round(cpu, 1),
            "memory_percent": round(psutil.virtual_memory().percent, 1),
        }
    except Exception:
        return {}


def get_recent_requests() -> list[dict]:
    try:
        redis_client = get_redis_client()
        raw_entries = redis_client.lrange(RECENT_REQUESTS_KEY, 0, RECENT_REQUEST_LIMIT - 1)
        recent_requests = []

        for item in raw_entries:
            try:
                entry = json.loads(item)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue

            normalized = _normalize_request_entry(entry)
            if normalized is not None:
                recent_requests.append(normalized)

        return recent_requests
    except Exception as exc:
        logger.warning("[db_monitor] recent request fetch error: %s", exc)
        return []


def get_request_count() -> int:
    try:
        now = time.time()
        redis_client = get_redis_client()
        pipeline = redis_client.pipeline(transaction=False)
        pipeline.zremrangebyscore(REQUEST_TIMESTAMPS_KEY, 0, now - REQUEST_WINDOW_SECONDS)
        pipeline.zcount(REQUEST_TIMESTAMPS_KEY, now - REQUEST_WINDOW_SECONDS, "+inf")
        _, count = pipeline.execute()
        return int(count or 0)
    except Exception as exc:
        logger.warning("[db_monitor] request count fetch error: %s", exc)
        return 0


def get_rps():
    return get_request_count()


def get_slow_apis():
    return get_recent_requests()