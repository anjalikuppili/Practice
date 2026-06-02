from django.db import models
from django.conf import settings
from django.utils.timezone import now
from datetime import timedelta


class LeaveSummary(models.Model):
    # Link to Django's built-in User model
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="leave_summaries"
    )

    # Basic employee details
    department = models.CharField(max_length=100)
    designation = models.CharField(max_length=100, blank=True, null=True)

    # Leave type options
    LEAVE_TYPE_CHOICES = [
        ("Sick", "Sick"),
        ("Casual", "Casual"),
        ("Earned", "Earned"),
        ("Other", "Other"),
    ]
    leave_type = models.CharField(max_length=50, choices=LEAVE_TYPE_CHOICES)

    # Dates
    start_date = models.DateField()
    end_date = models.DateField()

    # Total leave days
    total_days = models.PositiveIntegerField(editable=False, default=0)

    # Leave reason
    reason = models.TextField()

    # Manager/Admin permissions
    manager_permission = models.CharField(
        max_length=50,
        default="Pending",
        choices=[
            ("Pending", "Pending"),
            ("Approved", "Approved"),
            ("Rejected", "Rejected"),
        ]
    )
    admin_permission = models.CharField(
        max_length=50,
        default="Pending",
        choices=[
            ("Pending", "Pending"),
            ("Approved", "Approved"),
            ("Rejected", "Rejected"),
        ]
    )

    # Status tracking
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")

    # Audit fields
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_date"]
        verbose_name = "Leave Summary"
        verbose_name_plural = "Leave Summaries"

    def save(self, *args, **kwargs):
        """
        Automatically calculate total leave days before saving.
        """
        if self.start_date and self.end_date:
            self.total_days = (self.end_date - self.start_date).days + 1
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.employee.get_full_name()} - {self.leave_type} ({self.status})"
