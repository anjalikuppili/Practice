# AI_REPO_MAP.md

## Repository Overview

This repository contains a **Django-based HRM + CRM platform** with real-time collaboration features and messaging.

The system supports employee management, recruitment, payroll, leads, support tickets, internal chat, and collaborative tools.

The project uses **Django Channels for WebSockets**, **Redis for messaging infrastructure**, **Celery for background jobs**, and **MySQL as the main database**.

Deployment is containerized using **Docker Compose**, with **Nginx acting as the reverse proxy**.

---

# Core Technology Stack

Backend

* Python 3.10
* Django 4.2
* Django Channels
* Celery

Infrastructure

* Redis
* MySQL 8
* Docker
* Nginx

ASGI Runtime

* Gunicorn
* Uvicorn worker class

Real-Time Systems

* Django Channels
* Redis channel layer

AI / Vision

* dlib
* face_recognition

Cloud Services

* Firebase Admin SDK

---

# Repository Entry Points

Main startup files:

manage.py
CRM/asgi.py
CRM/settings.py
CRM/urls.py
CRM/celery.py

---

# Docker Services

docker-compose services:

app
daphne
nginx
redis
db
celery
celery_beat
chat_worker

---

# Django Apps

## loginapp

Handles authentication and login workflows.

Key responsibilities:

* login flows
* session management
* authentication utilities

---

## dashboard_base

Common dashboard components shared across roles.

Provides:

* base templates
* navigation
* shared UI components

---

## dashboard_employee

Employee-specific dashboard views and UI.

---

## dashboard_admin

Admin dashboard features.

Includes:

* administrative panels
* system monitoring tools

---

## dashboard_manager

Manager role dashboards.

---

## add_employee

Employee onboarding system.

Handles:

* employee creation
* onboarding workflows
* employee profile setup

---

## leaves

Leave request system.

---

## leave_summary

Aggregated leave analytics and summaries.

---

## candidates

Candidate management module.

Used for:

* recruitment pipeline
* candidate tracking

---

## tasks

Internal task management.

---

## payroll

Payroll calculations and salary management.

---

## reports

Reporting and analytics generation.

---

## notifications

Notification delivery system.

Capabilities may include:

* in-app notifications
* push notifications
* system alerts

---

## leads

CRM leads management.

---

## support_ticket

Customer support ticket system.

---

## etimeoffice

Time tracking or attendance integration module.

---

## client

Client management system.

---

## guest_login

Guest access workflows.

---

## trainee

Training or trainee management module.

---

## liveshare

Real-time collaboration tools.

Likely used for:

* collaborative editing
* shared sessions
* live updates

---

## employee_chat

Real-time messaging system.

Important components:

employee_chat/
consumers.py
routing.py
tasks.py
management/commands/chat_worker.py

The chat worker runs as a dedicated process.

---

## media_manager

Handles media uploads and file storage.

---

# Real-Time Systems

Real-time features are implemented with **Django Channels**.

Key flow:

Browser
→ WebSocket connection
→ Django Channels consumer
→ Redis channel layer
→ broadcast to connected clients

---

# Background Processing

Celery is used for asynchronous tasks.

Services:

celery worker
celery beat scheduler

Possible workloads:

* scheduled jobs
* notifications
* background processing
* heavy async tasks

---

# Redis Usage

Redis is used for:

* Channels layer
* Celery broker
* message distribution
* future caching features

---

# Static and Media Files

Static files location:

/app/staticfiles

Media uploads:

/app/media

Nginx serves these directly.

---

# Reverse Proxy

Nginx routes:

/static → staticfiles
/media → media
/ws → websocket connections
/ → Django application

---

# AI Navigation Guide

When analyzing this repository:

1. Identify the relevant Django app.
2. Start with models.py to understand data structures.
3. Check services or tasks for business logic.
4. Review views.py or consumers.py depending on HTTP vs WebSocket.
5. Inspect templates and static files for frontend logic.

Avoid scanning the entire repository unless necessary.

---

# Development Notes

Guidelines when modifying code:

* Keep business logic inside apps.
* Avoid heavy logic in templates.
* Keep WebSocket consumers non-blocking.
* Use Celery for long-running tasks.
