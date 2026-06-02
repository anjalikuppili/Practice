from django.db import models
from django.utils import timezone


class Ticket(models.Model):
    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('normal', 'Normal'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('emergency', 'Emergency'),
    ]

    STATUS_CHOICES = [
        ('open', 'Open'),
        ('in_process', 'Under Process'),
        ('closed', 'Closed'),
    ]

    CATEGORY_CHOICES = [
        ('graphic_designing', 'Graphic Designing'),
        ('customer_support', 'Customer Support'),
        ('web_design_issues', 'Web Design Issues'),
        ('php_issues', 'PHP Issues'),
        ('mobile_app_issues', 'Mobile App Issues'),
        ('digital_marketing', 'Digital Marketing'),
        ('testing', 'Testing'),
        ('game_development', 'Game Development'),
        ('video_editing', 'Video Editing'),
    ]

    # ─── MAIN INFO ──────────────────────────────
    subject = models.CharField(max_length=200)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES)
    details = models.TextField()
    documents = models.FileField(upload_to='documents/', blank=True, null=True)

    # ─── REPORTER INFO ──────────────────────────
    created_by_name = models.CharField(max_length=100, blank=True)
    created_by_email = models.EmailField(blank=True)
    created_by_phone = models.CharField(max_length=20, blank=True)
    location = models.CharField(max_length=100, blank=True)

    # ─── ASSIGNMENT INFO ────────────────────────
    assigned_to = models.CharField(max_length=100, blank=True)
    department = models.CharField(max_length=100, blank=True)

    # ─── META ───────────────────────────────────
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='normal')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    date_created = models.DateTimeField(default=timezone.now)
    last_updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.subject} - {self.created_by_name or 'Anonymous'}"
