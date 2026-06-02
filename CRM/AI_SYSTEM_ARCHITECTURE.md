# AI_SYSTEM_ARCHITECTURE.md

## System Overview

This project is a **containerized Django HRM + CRM platform** with real-time communication features.

The system uses an **ASGI architecture** to support both HTTP and WebSocket protocols.

Infrastructure is orchestrated using **Docker Compose**.

---

# Runtime Architecture

High-level request flow:

Client Browser
│
▼
Nginx Reverse Proxy
│
▼
Gunicorn (Uvicorn workers)
│
▼
Django ASGI Application
│
┌───────────────┬───────────────┐
│               │               │
HTTP API     WebSockets        Celery
│               │               │
▼               ▼               ▼
MySQL        Redis           Redis

---

# Docker Services

## crm_app

Main application image used by multiple services.

Contains:

* Django project
* dependencies
* Python environment

---

## crm_daphne

Runs the ASGI server using Gunicorn with Uvicorn workers.

Handles:

HTTP requests
WebSocket connections

---

## crm_nginx

Public entry point.

Responsibilities:

* reverse proxy
* static file serving
* media file serving
* WebSocket proxying

---

## crm_mysql

Primary relational database.

Stores:

users
employees
messages
CRM data
documents

---

## crm_redis

Redis server used for messaging infrastructure.

Responsibilities:

* channel layer
* Celery broker
* distributed communication

---

## crm_celery

Celery worker processing asynchronous tasks.

---

## crm_celery_beat

Celery scheduler for periodic jobs.

---

## crm_chat_worker

Dedicated worker running:

python manage.py chat_worker

Used for specialized message queue processing for chat.

---

# WebSocket Architecture

WebSockets are routed through Nginx.

Route:

/ws/

Flow:

Client
→ Nginx
→ Gunicorn ASGI worker
→ Django Channels consumer
→ Redis channel layer
→ broadcast to connected users

---

# Celery Task System

Celery workers process background tasks.

Possible tasks include:

* notifications
* background jobs
* scheduled tasks
* heavy processing

Celery Beat schedules recurring tasks.

---

# Redis Topology

Redis acts as the distributed messaging backbone.

Used for:

Channels layer
Celery broker
Pub/Sub messaging

Future potential uses:

caching
presence tracking

---

# Database Layer

Primary database: **MySQL 8**

Configured with:

UTF8MB4 encoding
connection limit tuning

MySQL stores persistent application data.

---

# Static and Media Storage

Static files are collected into:

/app/staticfiles

Media uploads are stored in:

/app/media

Nginx serves these files directly for performance.

---

# Large File Handling

Nginx configuration allows uploads up to:

1 GB

Request buffering is disabled to allow streaming uploads.

---

# Security Considerations

Security mechanisms include:

* Django authentication
* session management
* reverse proxy header forwarding
* container isolation

---

# Scaling Strategy

Horizontal scaling options:

Add additional ASGI containers.
Scale Celery workers.
Scale Redis if needed.

Nginx can load balance across multiple application containers.

---

# Deployment Strategy

Deployment is performed via Docker Compose.

Key components:

application container
database container
Redis container
Nginx proxy

Environment configuration is provided through `.env`.

---

# Observability

Logs can be monitored via Docker.

Services produce logs for:

application runtime
Celery workers
Nginx access logs

---

# Future Architecture Extensions

Potential improvements:

* Redis clustering
* Kubernetes deployment
* CDN for static assets
* distributed caching
* microservice extraction

---

# AI Analysis Guidelines

When analyzing the system:

1. Determine whether the feature uses HTTP, WebSocket, or Celery.
2. Trace request flow through Nginx to Django.
3. Identify the relevant Django app.
4. Review consumers for real-time behavior.
5. Review Celery tasks for background work.
