from django.db import models
from django.contrib.auth.models import AbstractUser
from add_employee.models import Employee
from django.conf import settings
 
 
 
class LeaveConfiguration(models.Model):
    leave_name = models.CharField(max_length=100)
    short_code = models.CharField(max_length=10)
    number_of_leaves = models.IntegerField()
    yearly_quota = models.IntegerField()
    monthly_limit = models.IntegerField()
    carry_forward = models.CharField(max_length=3, choices=[('yes', 'Yes'), ('no', 'No')])
    procedure = models.TextField()
 
    class Meta:
        verbose_name = 'Leave Configuration'
        verbose_name_plural = 'Leave Configurations'
 
    def __str__(self):
        return self.leave_name
   
 
class LeaveRequest(models.Model):
    employee = models.ForeignKey('add_employee.Employee', on_delete=models.CASCADE)
    leave_type = models.ForeignKey(LeaveConfiguration, on_delete=models.CASCADE)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField()
    status = models.CharField(max_length=20, default='Pending')
    created_at = models.DateTimeField(auto_now_add=True)
    admin_permission = models.CharField(
        max_length=20,
        choices=[('APPROVED', 'Approved'), ('REJECTED', 'Rejected'), ('PENDING', 'Pending')],
        default='PENDING')
 
    class Meta:
        verbose_name = 'Leave Request'
        verbose_name_plural = 'Leave Requests'
    def __str__(self):
        return f"{self.employee} - {self.leave_type} ({self.status})"
         
 
 
class Leave(models.Model):
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="leaves",
        null=True,
        blank=True,db_index=True
    )
    department = models.CharField(max_length=100)
    designation = models.CharField(max_length=100, blank=True, null=True)
    leave_type = models.CharField(max_length=50)
    start_date = models.DateField(null=True, blank=True, db_index=True)
    end_date = models.DateField(null=True, blank=True)
    leave_name = models.CharField(max_length=100, null=True, blank=True)
    short_code = models.CharField(max_length=20, null=True, blank=True)
    number_of_leaves = models.PositiveIntegerField(null=True, blank=True)
    monthly_limit = models.PositiveIntegerField(null=True, blank=True)
    yearly_quota = models.PositiveIntegerField(null=True, blank=True)
    carry_forward = models.CharField(
        max_length=3,
        choices=[('Yes', 'Yes'), ('No', 'No')],
        default='No',
        null=True,
        blank=True
    )
    procedure = models.TextField(null=True, blank=True)
    reason = models.TextField(blank=True, null=True)
    attachment = models.FileField(upload_to="leave_docs/", null=True, blank=True)
    manager_permission = models.CharField(max_length=50, default="Pending")
    admin_permission = models.CharField(max_length=50, default="Pending",db_index=True)
    status = models.CharField(
        max_length=20,
        choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")],
        default="pending"
    ,db_index=True)
    # Leave duration
    leave_mode = models.CharField(
        max_length=10,
        choices=[("full", "Full Day"), ("half", "Half Day")],
        default="full"
    )
 
    half_day_type = models.CharField(
        max_length=20,
        choices=[
            ("first_half", "First Half"),
            ("second_half", "Second Half")
        ],
        null=True,
        blank=True
    )
 
    # Calculated final days (after excluding holiday/weekoff)
    calculated_days = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True
    )
 
    # Cancellation tracking
    is_cancelled = models.BooleanField(default=False, db_index=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["employee", "status","is_cancelled"]),
        ]
 
    def __str__(self):
            return f"{self.leave_name} ({self.short_code})"
           
 
    @property
    def total_days(self):
        if self.start_date and self.end_date:
            return (self.end_date - self.start_date).days + 1
        return None
 
class Holiday(models.Model):
    start_date = models.DateField()
    end_date = models.DateField()
    holiday_name = models.CharField(max_length=255)
    num_days = models.IntegerField()
 
    def __str__(self):
        return f"{self.holiday_name} ({self.start_date} - {self.end_date})"
   
# leaves/models.py
 
class LeaveBalance(models.Model):
    employee = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="leave_balance"
    )
 
    year = models.PositiveIntegerField()
    carried_forward = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=0
    )
 
    updated_at = models.DateTimeField(auto_now=True)
 
    def __str__(self):
        return f"{self.employee} - {self.year} ({self.carried_forward})"
 
 