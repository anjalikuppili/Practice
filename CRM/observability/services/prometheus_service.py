import logging
import requests

logger = logging.getLogger(__name__)

PROMETHEUS_BASE_URL = "http://prometheus:9090"

# Fast-fail timeout: 3s connect + 3s read.
# Prometheus should respond in <100ms on a healthy system.
# 3s gives enough headroom for a loaded Prometheus without blocking
# the entire dashboard render for 5s on every slow query.
_CONNECT_TIMEOUT = 3
_READ_TIMEOUT    = 3


class PrometheusService:

    @staticmethod
    def query(query: str):
        """
        Execute a PromQL instant query.

        Returns:
          list  — on success (may be empty if no series match)
          dict  — {"error": "<type>"} on any failure

        Error types:
          "timeout"          — connect or read timed out
          "connection_error" — Prometheus unreachable (down, wrong host)
          "http_error"       — Prometheus returned 4xx/5xx
          "parse_error"      — response JSON was malformed
          "<message>"        — unexpected exception
        """
        try:
            response = requests.get(
                f"{PROMETHEUS_BASE_URL}/api/v1/query",
                params={"query": query},
                timeout=(_CONNECT_TIMEOUT, _READ_TIMEOUT),
            )
            response.raise_for_status()
            data = response.json()
            return data.get("data", {}).get("result", [])

        except requests.exceptions.Timeout:
            logger.warning("Prometheus query timed out | query=%s", query[:120])
            return {"error": "timeout"}
        except requests.exceptions.ConnectionError as e:
            logger.warning(
                "Prometheus connection failed | query=%s | error=%s",
                query[:120], type(e).__name__,
            )
            return {"error": "connection_error"}
        except requests.exceptions.HTTPError as e:
            status_code = e.response.status_code if e.response is not None else "?"
            logger.warning(
                "Prometheus HTTP error | query=%s | status=%s",
                query[:120], status_code,
            )
            return {"error": "http_error"}
        except ValueError as e:
            # JSON decode failure
            logger.warning(
                "Prometheus response parse error | query=%s | error=%s",
                query[:120], e,
            )
            return {"error": "parse_error"}
        except Exception as e:
            logger.warning(
                "Prometheus query failed | query=%s | error=%s",
                query[:120], e,
            )
            return {"error": str(e)}

    @staticmethod
    def is_error(result) -> bool:
        """Return True if a query() result represents a failure."""
        return isinstance(result, dict) and "error" in result

    @staticmethod
    def _query_single_value(query: str):
        """
        Execute a scalar PromQL query and return the float value, or None.
        Returns None on any failure (timeout, connection error, empty result).
        """
        result = PrometheusService.query(query)

        if PrometheusService.is_error(result):
            return None

        if not result:
            return None

        first = result[0].get("value", [])
        if len(first) < 2:
            return None

        try:
            return float(first[1])
        except (TypeError, ValueError):
            return None

    @staticmethod
    def query_cpu_usage():
        query = "100 - (avg by(instance)(irate(node_cpu_seconds_total{mode=\"idle\"}[1m])) * 100)"
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return max(0.0, min(100.0, value))

    @staticmethod
    def query_memory_usage():
        query = "((node_memory_MemTotal_bytes - node_memory_MemAvailable_bytes) / node_memory_MemTotal_bytes) * 100"
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return max(0.0, min(100.0, value))

    @staticmethod
    def query_average_response_time():
        """
        Calculates average Django response time in milliseconds.
        Uses rate over 1 minute window.
        """
        query = (
            'rate(django_http_requests_latency_including_middlewares_seconds_sum[1m]) / '
            'rate(django_http_requests_latency_including_middlewares_seconds_count[1m])'
        )
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        # Convert seconds to milliseconds and round to clean integer
        return round(value * 1000)

    @staticmethod
    def query_request_throughput():
        """
        Calculates total Django request throughput (RPS).
        Uses sum of rates over 1 minute window.
        """
        query = "sum(rate(django_http_requests_total_by_method_total[1m]))"
        value = PrometheusService._query_single_value(query)
        if value is None:
            return 0.0
        # Return rounded float for clean display like 12.4 req/s
        return round(float(value), 1)

    @staticmethod
    def query_redis_memory():
        """
        Returns Redis memory usage in MB.
        """
        query = "redis_memory_used_bytes"
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return round(float(value) / (1024 * 1024), 1)

    @staticmethod
    def query_redis_clients():
        """
        Returns number of connected Redis clients.
        """
        query = "redis_connected_clients"
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return int(value)

    @staticmethod
    def query_redis_hit_rate():
        """
        Calculates Redis cache hit rate percentage.
        """
        query = (
            "(rate(redis_keyspace_hits_total[1m]) / "
            "(rate(redis_keyspace_hits_total[1m]) + rate(redis_keyspace_misses_total[1m]))) * 100"
        )
        value = PrometheusService._query_single_value(query)
        if value is None:
            return None
        return round(float(value), 1)

    @staticmethod
    def query_top_endpoints():
        """
        Returns top 10 Django endpoints by request throughput over 5m.
        Uses the stable django_http_requests_total_by_view_transport_method_total metric.
        """
        query = "topk(10, rate(django_http_requests_total_by_view_transport_method_total[5m]))"
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return []

        endpoints = []
        for item in result:
            metric = item.get("metric", {})
            value = item.get("value", [])
            rps = float(value[1]) if len(value) > 1 else 0
            
            view = metric.get('view')
            method = metric.get('method')
            
            if view and method:
                endpoints.append({
                    "view": view,
                    "method": method,
                    "rps": round(rps, 2)
                })
            
        # Sort by RPS descending
        return sorted(endpoints, key=lambda x: x['rps'], reverse=True)

    @staticmethod
    def query_http_error_rate():
        """
        Returns total HTTP error rate (4xx and 5xx) over 5m.
        """
        query = 'sum(rate(django_http_responses_total_by_status_total{status=~"5..|4.."}[5m]))'
        value = PrometheusService._query_single_value(query)
        if value is None:
            return 0.0
        return round(float(value), 2)

    @staticmethod
    def query_http_error_percentage():
        """
        Calculates percentage of failed requests over 5m.
        """
        query = (
            'sum(rate(django_http_responses_total_by_status_total{status=~"5..|4.."}[5m])) / '
            'sum(rate(django_http_responses_total_by_status_total[5m])) * 100'
        )
        value = PrometheusService._query_single_value(query)
        if value is None:
            return 0.0
        return round(float(value), 2)

    @staticmethod
    def query_failing_endpoints():
        """
        Returns top 5 failing Django endpoints over 5m.
        """
        query = 'topk(5, rate(django_http_responses_total_by_status_view_method_total{status=~"5..|4.."}[5m]))'
        result = PrometheusService.query(query)
        if not result or isinstance(result, dict):
            return []

        failing = []
        for item in result:
            metric = item.get("metric", {})
            value = item.get("value", [])
            error_rate = float(value[1]) if len(value) > 1 else 0
            
            failing.append({
                "view": metric.get("view", "unknown"),
                "method": metric.get("method", "unknown"),
                "status": metric.get("status", "unknown"),
                "error_rate": round(error_rate, 2)
            })
        
        return sorted(failing, key=lambda x: x['error_rate'], reverse=True)

