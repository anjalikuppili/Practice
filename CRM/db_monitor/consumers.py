import json
import logging

from channels.generic.websocket import AsyncWebsocketConsumer

logger = logging.getLogger(__name__)

GROUP_NAME = 'db_monitor'


class DBMonitorConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for the DB Monitor dashboard.
    Only accepts connections from authenticated admin users.
    """

    async def connect(self):
        user = self.scope.get('user')

        # Strict admin-only gate
        if (
            user is None
            or not user.is_authenticated
            or getattr(user, 'role', '') != 'admin'
        ):
            logger.warning('[db_monitor] Unauthorized WS connection attempt.')
            await self.close(code=4403)
            return

        await self.channel_layer.group_add(GROUP_NAME, self.channel_name)
        await self.accept()
        logger.info('[db_monitor] WS connected: %s', user.email)

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(GROUP_NAME, self.channel_name)

    # Client → server (no commands expected, but kept for completeness)
    async def receive(self, text_data=None, bytes_data=None):
        pass

    # ── Group message handler ─────────────────────────────────────
    async def db_monitor_update(self, event):
        """
        Called by group_send from the worker.
        Forwards payload to the WebSocket client.
        """
        await self.send(text_data=json.dumps(event['payload']))