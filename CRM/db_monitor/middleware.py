import json
import logging
import time
import uuid

from db_monitor.redis_client import get_redis_client

logger = logging.getLogger(__name__)

RECENT_REQUESTS_KEY = "recent_requests"
REQUEST_TIMESTAMPS_KEY = "rps_timestamps"
RECENT_REQUEST_LIMIT = 15
REQUEST_WINDOW_SECONDS = 10


class RequestMonitoringMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start_time = time.perf_counter()
        status_code = 500

        try:
            response = self.get_response(request)
            status_code = getattr(response, "status_code", 200)
            return response
        finally:
            duration = round(time.perf_counter() - start_time, 3)
            self._store_request(request, duration, status_code)

    def _store_request(self, request, duration, status_code):
        try:
            now = time.time()
            entry = {
                "method": request.method,
                "path": request.path,
                "time": duration,
                "status": int(status_code),
            }
            member = f"{now:.6f}:{uuid.uuid4().hex}"

            redis_client = get_redis_client()
            pipeline = redis_client.pipeline(transaction=False)
            pipeline.lpush(
                RECENT_REQUESTS_KEY,
                json.dumps(entry, separators=(",", ":")),
            )
            pipeline.ltrim(RECENT_REQUESTS_KEY, 0, RECENT_REQUEST_LIMIT - 1)
            pipeline.zadd(REQUEST_TIMESTAMPS_KEY, {member: now})
            pipeline.zremrangebyscore(
                REQUEST_TIMESTAMPS_KEY,
                0,
                now - REQUEST_WINDOW_SECONDS,
            )
            pipeline.execute()
        except Exception as exc:
            logger.warning("[db_monitor] request tracking failed: %s", exc)