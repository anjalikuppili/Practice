"""
Management command: db_monitor_worker

Run this as a separate process / Docker service:
    python manage.py db_monitor_worker

Every 5 seconds it:
  1. Collects MySQL metrics (read-only)
  2. Analyzes alerts
  3. Stores snapshot in Redis
  4. Broadcasts to the 'db_monitor' channel group (WebSocket)
"""

import logging
import time

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from db_monitor.redis_client import get_redis_client
from db_monitor.utils import (
    analyze_alerts,
    collect_metrics,
    get_recent_requests,
    get_request_count,
    get_system_metrics,
    store_metrics_in_redis,
)

logger = logging.getLogger(__name__)

POLL_INTERVAL = 5
GROUP_NAME = "db_monitor"


class Command(BaseCommand):
    help = "Background worker: collects DB metrics every 5 s and pushes to WebSocket."

    def handle(self, *args, **options):
        self.stdout.write(
            self.style.SUCCESS(f" DB Monitor Worker started (interval={POLL_INTERVAL}s)")
        )

        channel_layer = get_channel_layer()

        while True:
            close_old_connections()
            try:
                metrics = collect_metrics()
                alerts = analyze_alerts(metrics)
                request_count = get_request_count()
                recent_requests = get_recent_requests()

                redis_client = get_redis_client()
                redis_client.set("db_monitor_worker_heartbeat", time.time(), ex=30)

                store_metrics_in_redis(metrics)

                payload = {
                    "metrics": metrics,
                    "alerts": alerts,
                    "system": get_system_metrics(),
                    "request_count": request_count,
                    "recent_requests": recent_requests,
                    "rps": request_count,
                    "slow_apis": recent_requests,
                }

                async_to_sync(channel_layer.group_send)(
                    GROUP_NAME,
                    {
                        "type": "db_monitor_update",
                        "payload": payload,
                    },
                )

                self.stdout.write(
                    "[db_monitor] conns={threads_connected} | running={threads_running} "
                    "| slow={slow_queries} | alerts={n}".format(
                        **metrics,
                        n=len(alerts),
                    )
                )

            except KeyboardInterrupt:
                self.stdout.write(self.style.WARNING("\nWorker stopped by user."))
                break

            except Exception as exc:
                self.stderr.write(self.style.ERROR(f"[db_monitor] Worker error: {exc}"))
                logger.exception("[db_monitor] Worker exception")

            time.sleep(POLL_INTERVAL)