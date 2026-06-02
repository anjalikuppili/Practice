# AI_DEVELOPER_GUIDE.md

## Purpose

This document defines **development rules, architecture constraints, and modification guidelines** for AI systems working on the CRM codebase.

AI tools must follow these rules to avoid breaking:

* WebSocket messaging
* Redis queue workflows
* Celery background tasks
* Django architecture boundaries

This guide ensures that AI behaves like a **senior engineer familiar with the project**.

---

# System Overview

This project is a **Django HRM + CRM platform** with real-time collaboration and messaging.

Core technologies:

Backend

* Python 3.10
* Django 4.2
* Django Channels

Infrastructure

* Redis (channels, cache, Celery broker)
* MySQL database
* Docker containers
* Nginx reverse proxy

Async Processing

* Celery workers
* Dedicated chat worker

Realtime Systems

* WebSockets via Channels
* Redis channel layer

Frontend

* Vanilla JavaScript (chat controller)
* HTML templates

---

# Architecture Layers

The system follows a layered architecture.

```
Browser
  │
  ▼
Nginx
  │
  ▼
Gunicorn + Uvicorn
  │
  ▼
Django ASGI
  │
 ├── HTTP Views
 ├── WebSocket Consumers
 └── Celery Tasks
  │
  ▼
Redis / MySQL
```

Each layer has strict responsibilities.

---

# Django Application Structure

The project contains many domain modules.

Examples:

Authentication

* loginapp
* guest_login

Dashboards

* dashboard_admin
* dashboard_manager
* dashboard_employee

HRM

* add_employee
* leaves
* leave_summary
* payroll
* etimeoffice
* trainee

CRM

* leads
* client
* candidates

Operations

* tasks
* support_ticket
* reports

Real-time systems

* employee_chat
* liveshare

Utilities

* notifications
* media_manager

---

# Custom User Model

The project uses a custom user model.

```
AUTH_USER_MODEL = "add_employee.Employee"
```

Rules:

AI must **never import Django's default User model**.

Always use:

```
from django.contrib.auth import get_user_model
User = get_user_model()
```

---

# WebSocket Architecture

WebSockets are implemented using **Django Channels**.

Entry point:

```
CRM/asgi.py
```

Protocol router:

```
ProtocolTypeRouter
 ├── HTTP → Django
 └── WebSocket → Channels routing
```

Routing modules:

```
employee_chat.routing
liveshare.routing
```

WebSocket authentication uses:

```
AuthMiddlewareStack
```

---

# Chat System Architecture

The chat system is implemented in `employee_chat`.

Message flow:

```
Browser
   │
   ▼
WebSocket Consumer
   │
   ▼
Redis queue
   │
   ▼
chat_worker
   │
   ▼
Database write
   │
   ▼
Push notifications
```

Key components:

```
employee_chat/
    consumers.py
    routing.py
    tasks.py
    management/commands/chat_worker.py
```

Rules:

AI must **not perform heavy work inside consumers**.

Consumers should:

* validate requests
* enqueue work
* broadcast updates

---

# Redis Usage

Redis serves multiple roles.

Channel Layer

```
channels_redis.core.RedisChannelLayer
```

Celery Broker

```
CELERY_BROKER_URL = REDIS_URL
```

Cache

```
django_redis.cache.RedisCache
```

Sessions

```
SESSION_ENGINE = "django.contrib.sessions.backends.cache"
```

Rules:

AI must **never bypass Redis channel layer** for WebSocket broadcast.

---

# Celery Task Architecture

Celery handles background tasks.

Services:

```
crm_celery
crm_celery_beat
```

Typical uses:

* notifications
* background processing
* scheduled jobs

Rules:

Long-running tasks must run in Celery.

Never block:

* HTTP views
* WebSocket consumers

---

# Chat Worker

A dedicated container runs:

```
python manage.py chat_worker
```

Purpose:

* process Redis queue
* persist messages
* send notifications

AI must **not move message persistence into WebSocket consumers**.

---

# Frontend Chat Architecture

The chat interface is controlled by:

```
static/js/chatpage.js
```

Responsibilities:

* WebSocket connection management
* message rendering
* offline caching
* presence updates
* typing indicators
* file uploads
* emoji picker
* message search
* pinning system

Important client subsystems:

Connection manager
Room subscription manager
Message memory cache
IndexedDB cache

---

# WebSocket Client Flow

```
open websocket
    ↓
receive event
    ↓
handleSocketMessage()
    ↓
dispatch event
    ↓
update UI
```

Supported events include:

```
send
edit
delete
delivered
seen
presence_update
typing
pin_message
unpin_message
members_added
group_updated
```

AI must **preserve this event protocol**.

---

# Message Rendering System

Messages are rendered using:

```
createMessageWrapper()
```

Supported message types:

```
text
code
image
file
```

Code messages use:

```
renderCodeBlock()
```

Rules:

AI must keep rendering logic consistent.

Never mix raw HTML with unsanitized user input.

Always escape text using:

```
escapeHtml()
```

---

# Offline Support

The chat client supports offline operation.

Features:

* IndexedDB message cache
* memory cache
* offline UI mode
* reconnection logic

Functions involved:

```
tryRenderRoomFromIndexedCache()
saveCurrentRoomSnapshotToMemoryCache()
persistVisibleMessagesToIndexedCache()
```

AI must not remove offline fallback logic.

---

# Presence System

Presence events include:

```
online
idle
offline
```

Updates occur through WebSocket events.

Client updates DOM using:

```
applyPresenceToDom()
```

---

# Typing Indicators

Typing events use:

```
action: "typing"
```

Client logic:

```
sendTypingState()
handleTypingEvent()
renderTypingIndicator()
```

Rules:

Typing signals must be throttled.

---

# Message Status System

Delivery states:

```
sent
delivered
seen
```

UI markers:

```
✓  sent
✓✓ delivered
✓✓ blue seen
```

Handlers:

```
handleDeliveredStatus()
handleSeenStatus()
```

---

# File Upload Architecture

Uploads use AJAX.

Process:

```
uploadFileWithProgress()
```

Features:

* progress bars
* cancellation
* retry logic

Uploads are sent to:

```
UPLOAD_URL
```

---

# Database Rules

MySQL is the primary database.

Encoding:

```
utf8mb4
```

Rules:

AI must always create migrations when altering models.

Never modify database schema manually.

---

# Security Rules

Authentication:

Django session authentication.

CSRF protection enabled.

Rules:

AI must include CSRF tokens for all POST requests.

---

# Frontend Rules

The frontend uses plain JavaScript.

Guidelines:

Do not introduce large frameworks.

Prefer modular helper functions.

Preserve existing DOM structure.

---

# Code Modification Rules

When modifying backend code:

1. Identify correct Django app.
2. Avoid cross-app dependencies.
3. Keep business logic out of views.
4. Use services or tasks for complex logic.

When modifying WebSockets:

1. Keep consumers lightweight.
2. Do not block event loop.
3. Use Redis queues for heavy work.

---

# Safe Refactoring Guidelines

AI must never refactor:

```
WebSocket protocol structure
Redis message queue
Celery task routing
database schema
```

without explicit instruction.

---

# Debugging Playbook

WebSocket issues:

Check

```
Redis
Channels layer
consumer routing
```

Chat worker issues:

Check

```
chat_worker container
Redis queue
Celery logs
```

Frontend issues:

Check

```
WebSocket connection
event payload format
DOM rendering
```

---

# AI Editing Guidelines

When generating patches:

1. Change minimal code.
2. Preserve architecture.
3. Avoid rewriting modules.
4. Maintain backward compatibility.

---

# AI Navigation Strategy

When analyzing the repository:

1. Identify relevant Django app.
2. Inspect models.
3. Inspect views or consumers.
4. Inspect templates and JS.

Avoid scanning the entire repository unless required.

---

# Final Note

This project contains advanced systems:

* real-time messaging
* offline chat caching
* Redis queue workers
* presence tracking

AI must treat these systems as **critical infrastructure**.
