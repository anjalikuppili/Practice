from django.contrib.auth.models import AbstractUser
from django.db import models
from .storage import OverwriteStorage
import uuid

from django.contrib.auth.base_user import BaseUserManager

class EmployeeManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email is required")

        email = self.normalize_email(email)

        # IMPORTANT FIX

        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user
    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)
    


class NotificationSetting(models.Model):

    employee = models.OneToOneField('Employee', on_delete=models.CASCADE, related_name='notification_setting')
    notification_to_own = models.BooleanField(default=False)
    notification_to_manager = models.BooleanField(default=False)
    notification_to_admin = models.BooleanField(default=False)


class Employee(AbstractUser):
    def employee_image_path(instance, filename):
        ext = filename.split('.')[-1]
 
        first = (instance.first_name or "employee").lower().replace(" ", "_")
        last = (instance.last_name or "user").lower().replace(" ", "_")
 
        unique = uuid.uuid4().hex[:8]
 
        filename = f"{first}_{last}_{unique}.{ext}"
        return f"profiles/{filename}"
   
    def employee_profile_image_path(instance, filename):
        ext = filename.split('.')[-1]
 
        first = (instance.first_name or "employee").lower().replace(" ", "_")
        last = (instance.last_name or "user").lower().replace(" ", "_")
 
        filename = f"{first}_{last}.{ext}"
 
        return f"Updated_profile_images/{filename}"
    
    username = None  
    first_name = models.CharField(max_length=150, db_index=True)

    last_name = models.CharField(max_length=150, db_index=True)

    objects = EmployeeManager()

    # Face encoding
    face_encoding = models.JSONField(null=True, blank=True)

    
    EXPERIENCE_CHOICES = [
        ('fresher', 'Fresher'),
        ('experienced', 'Experienced'),
    ]
    # EMP INFO

    email = models.EmailField(unique=True, null=False, blank=False,db_index=True)
    designation = models.CharField(max_length=100, null=True, blank=True,db_index=True)
    designation_name = models.CharField(max_length=100, null=True, blank=True,db_index=True)
    image = models.FileField(upload_to=employee_image_path, storage=OverwriteStorage(), null=True, blank=True)
    profile_image = models.FileField(upload_to=employee_profile_image_path,storage=OverwriteStorage(),null=True,blank=True)

    # EMP OFFICIAL INFO
    employee_code = models.CharField(max_length=50, unique=True, null=True, blank=True,db_index=True)
    job_title = models.CharField(max_length=100, null=True, blank=True,db_index=True)
    employee_type = models.CharField(max_length=20, default='Permanent')
    role = models.CharField(max_length=50, blank=True, default='Employee', db_index=True)
    experience_level = models.CharField(max_length=40, choices=EXPERIENCE_CHOICES, null=True, blank=True)

    department = models.CharField(max_length=100, null=True, blank=True,db_index=True)
    employee_manager = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL
    )
    location = models.CharField(max_length=100, null=True, blank=True)
    assigned_shift = models.ForeignKey(
        'add_employee.Shift', null=True, on_delete=models.SET_NULL
    )

    notification_to_own = models.BooleanField(default=False)
    notification_to_manager = models.BooleanField(default=False)
    notification_to_admin = models.BooleanField(default=False)
    fcm_token = models.CharField(max_length=255, blank=True, null=True)

    # PERSONAL INFO
    address1 = models.CharField(max_length=200, null=True, blank=True)
    address2 = models.CharField(max_length=200, blank=True)
    country = models.CharField(max_length=100, null=True, blank=True)
    state = models.CharField(max_length=100, null=True, blank=True)
    city = models.CharField(max_length=100, null=True, blank=True)
    zip_code = models.CharField(max_length=20, null=True, blank=True)
    mobile_number = models.CharField(max_length=20, null=True, blank=True)
    emergency_contact = models.CharField(max_length=20, null=True, blank=True)
    gender = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        choices=[('male', 'Male'), ('female', 'Female'), ('other', 'Other')]
    )

    # DATES
    join_date = models.DateField(null=True, blank=True)
    termination_date = models.DateField(null=True, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    electronic_signature = models.FileField(upload_to='signatures/', null=True, blank=True)
    employee_language = models.CharField(max_length=50, null=True, blank=True)

    # PAYROLL
    basic_salary = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    hra = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    conveyance_allowance = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    medical_allowance = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    other_allowance = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    bonus = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    uan_number = models.CharField(max_length=50, null=True, blank=True)
    bank_name = models.CharField(max_length=100, null=True, blank=True)
    account_number = models.CharField(max_length=50, null=True, blank=True)
    ifsc_code = models.CharField(max_length=20, null=True, blank=True)
    esi_number = models.CharField(max_length=50, null=True, blank=True)

    # TELECALLER LEADS RELATED
    total_calls = models.IntegerField(default=0)
    total_leads_picked = models.IntegerField(default=0)
    telecaller_leads_picked = models.IntegerField(default=0)
    reopen_leads_picked = models.IntegerField(default=0)
    total_lead_closed = models.IntegerField(default=0)
    closing_percentage = models.FloatField(default=0.0) 

    # LEAVE CONFIGURATION (merged from Leave model)
    leave_name = models.CharField(max_length=100, null=True, blank=True)
    leave_short_code = models.CharField(max_length=20, null=True, blank=True)
    number_of_leaves = models.PositiveIntegerField(null=True, blank=True)
    yearly_quota = models.PositiveIntegerField(null=True, blank=True)
    monthly_limit = models.PositiveIntegerField(null=True, blank=True)
    carry_forward = models.CharField(
        max_length=3,
        choices=[('yes','Yes'),('no','No')],
        default='no'
    )
    leave_procedure = models.TextField(blank=True, null=True)

    # LOGIN SETTINGS
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']
    employee_assigned_to = models.CharField(max_length=100, null=True, blank=True)
    assigned_to = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_users'
    )
    def save(self, *args, **kwargs):
        """Prevent self and circular manager references safely."""
        if self.pk and self.employee_manager_id == self.pk:
            self.employee_manager = None
        
        try:
            seen = set()
            m = self.employee_manager
            while m:
                if m.id in seen:
                    self.employee_manager = None
                    break
                seen.add(m.id)
                m = m.employee_manager
        except Exception:
            self.employee_manager = None
 
       
        try:
            from add_employee.models import Designation
            if self.designation and str(self.designation).isdigit():
                desig = Designation.objects.filter(id=self.designation).first()
                self.designation_name = desig.name if desig else None
            else:
                self.designation_name = self.designation
        except Exception:
            self.designation_name = None
 
        super().save(*args, **kwargs)
    
    def __str__(self):

            try:
                fn = self.first_name or ''
                ln = self.last_name or ''
                return (fn + ' ' + ln).strip() or 'Unnamed'
            except Exception:
                return f"Employee #{getattr(self, 'pk', 'Unknown')}"
 
    class Meta:
        verbose_name = "Employee"
        verbose_name_plural = "Employees"








class Department(models.Model):
    department_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return self.name

class Shift(models.Model):
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    in_time = models.TimeField()
    out_time = models.TimeField()
    hours = models.CharField(max_length=20)
    grace_period_minutes = models.PositiveIntegerField(default=120)  

    
    def __str__(self):
        return f"{self.name} ({self.code})"


class Designation(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name

class Holiday(models.Model):
    start_date = models.DateField()
    end_date = models.DateField()
    holiday_name = models.CharField(max_length=255)
    num_days = models.IntegerField()
    class Meta:
        indexes = [
            models.Index(fields=["start_date"]),
        ]

    def __str__(self):
        return f"{self.holiday_name} ({self.start_date} - {self.end_date})"



