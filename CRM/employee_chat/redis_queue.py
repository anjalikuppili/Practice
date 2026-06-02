import os
import json
import redis
from django.conf import settings

REDIS_URL = getattr(settings, "REDIS_URL", os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
r = redis.Redis.from_url(REDIS_URL, decode_responses=True)

# Queues
CHAT_INSERT_QUEUE = "chat:message:queue"
CHAT_EDIT_QUEUE = "chat:message:edit_queue"
CHAT_DELETE_QUEUE = "chat:message:delete_queue"
CHAT_STATUS_QUEUE = "chat:message:status_queue"
CHAT_PUSH_QUEUE = "chat:push:queue"

# Counter
CHAT_ID_COUNTER = "chat:message:id_counter"


def next_message_id():
    return int(r.incr(CHAT_ID_COUNTER))


def push_insert(payload: dict):
    r.rpush(CHAT_INSERT_QUEUE, json.dumps(payload))


def push_edit(payload: dict):
    r.rpush(CHAT_EDIT_QUEUE, json.dumps(payload))


def push_delete(payload: dict):
    r.rpush(CHAT_DELETE_QUEUE, json.dumps(payload))


def push_status(payload: dict):
    r.rpush(CHAT_STATUS_QUEUE, json.dumps(payload))


def push_chat_push(payload: dict):
    r.rpush(CHAT_PUSH_QUEUE, json.dumps(payload))
