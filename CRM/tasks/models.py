import json

from django.db import models
from add_employee.models import Employee, Department
from django.conf import settings
from django.utils import timezone


class Project(models.Model):
    project_name = models.CharField(max_length=255, unique=True)  # Ensuring unique project names
    employee_manager = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="managed_projects")
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(
        max_length=80,
        choices=[
            ("Started", "Started"),
            ("Not Started", "Not Started"),
            ("Inprogress", "Inprogress"),
            ("Pending", "Pending"),
            ("Completed", "Completed")
        ],
        default="Not Started"
    )
    priority = models.CharField(
        max_length=50,
        choices=[("Low", "Low"), ("Medium", "Medium"), ("High", "High")]
    )
    remarks = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.project_name

   



   
class Task(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True)  # Temporarily allow null
    task_title = models.CharField(max_length=255)
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    start_date = models.DateField()
    due_date = models.DateField()
    priority_choices = [('Low', 'Low'), ('Medium', 'Medium'), ('High', 'High')]
    priority = models.CharField(max_length=10, choices=priority_choices)
    review_choices = [
        ("Started", "Started"),
        ("Not Started", "Not Started"),
        ("Inprogress", "Inprogress"),
        ("Pending", "Pending"),
        ("Completed", "Completed")
    ]
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="tasks",null=True,blank=True)
    manager_review = models.CharField(max_length=20, choices=review_choices, default="Not Started")  # Dropdown for manager review
    employee_review = models.CharField(max_length=20, choices=review_choices, default="Not Started")
    remarks = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    #review completed field
    completed_at = models.DateTimeField(null=True, blank=True)
    remarks_data = models.JSONField(default=dict, blank=True)
    is_overdue = models.BooleanField(default=False)
    #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
    is_reassigned = models.BooleanField(default=False)
    previous_due_date = models.DateField(null=True, blank=True)
    is_due_updated = models.BooleanField(default=False)
    admin_reply_seen = models.BooleanField(default=True)
    @property
    def remark_status(self):
        try:
            remarks = json.loads(self.remarks) if self.remarks else {}

            if not remarks:
                return None

            has_red = False
            has_orange = False

            for row in remarks.values():
                emp = row.get("employee_remark", "").strip()
                admin = row.get("admin_remark", "").strip()
                seen = row.get("seen", True)

                # Employee sent, waiting admin
                if emp and not admin:
                    has_orange = True

                # Admin replied, employee not seen
                if emp and admin and not seen:
                    has_red = True

            if has_red:
                return "red"

            if has_orange:
                return "orange"

            return None

        except Exception:
            return None
    
    
    #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
    class Meta:
        indexes = [
            models.Index(fields=["employee"]),
            models.Index(fields=["manager_review"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["employee", "project", "start_date", "due_date"]),
        ]

    



    def __str__(self):
        return self.task_title





class Remark(models.Model):
    task = models.ForeignKey(Task, related_name="remark_set", on_delete=models.CASCADE)
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True)
    date = models.DateField(blank=True,null=True, )  
    employee_remark = models.TextField(blank=True, null=True,default="")
    manager_remark = models.TextField(blank=True, null=True,default="")
    task_status = models.CharField(max_length=50, blank=True)

    def __str__(self):
        return f"Remark for {self.task} by {self.employee} on {self.date}"
def default_remarks():
        return {
            "admin": [],
            "trainee": []
        }

        
class TraineeTask(models.Model):
    task_module = models.CharField(max_length=255, default="General")
    task_title = models.CharField(max_length=255)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True)
    trainee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="trainee_tasks")
    start_date = models.DateField()
    due_date = models.DateField()
    priority_choices = [('Low', 'Low'), ('Medium', 'Medium'), ('High', 'High')]
    priority = models.CharField(max_length=10, choices=priority_choices)
    review_choices = [
        ("Not Started", "Not Started"),
        ("Inprogress", "Inprogress"),
        ("Completed", "Completed")
    ]
    

    trainee_review = models.CharField(max_length=20, choices=review_choices, default="Not Started")
    remarks = models.TextField(blank=True, null=True)
    
    remarks_data = models.JSONField(
        default=default_remarks,
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    file_upload = models.FileField(upload_to='task_materials/', null=True, blank=True)

    def __str__(self):
        return f"{self.task_title} → {self.trainee}"
    




class TelecallerTask(models.Model):
    
    telecallertask_title = models.CharField(max_length=255,default="General")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True)
    telecaller = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="telecaller_tasks",null=True, blank=True,db_index=True)
    start_date = models.DateField(db_index=True)
    due_date = models.DateField()
    priority_choices = [('Low', 'Low'), ('Medium', 'Medium'), ('High', 'High')]
    priority = models.CharField(max_length=10, choices=priority_choices)
    review_choices = [
        ("Not Started", "Not Started"),
        ("Inprogress", "Inprogress"),
        ("Completed", "Completed")
    ]
    

    telecaller_review = models.CharField(max_length=20, choices=review_choices, default="Not Started")
    remarks = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now,db_index=True)
    file_upload = models.FileField(upload_to='task_materials/', null=True, blank=True)

    def __str__(self):
        return f"{self.telecallertask_title} → {self.telecaller}"
    
