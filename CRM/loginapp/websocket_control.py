from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


GLOBAL_LOGOUT_GROUP = "global_logout_group"


def broadcast_global_logout():
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    async_to_sync(channel_layer.group_send)(
        GLOBAL_LOGOUT_GROUP,
        {
            "type": "force.logout",
        },
    )
