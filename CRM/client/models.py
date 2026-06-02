from django.db import models
from add_employee.models import Employee

 
class Client(models.Model):
    CLIENT_TYPES = (
        ('new', 'New / Existing Client'),
        ('experience', 'Client with Prior Experience'),
    )
 
    client_type = models.CharField(max_length=20, choices=CLIENT_TYPES)
    created_at = models.DateTimeField(auto_now_add=True)

    lead = models.ForeignKey(   
        "leads.Lead",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="client_profile"
    )

 
    invoice = models.ForeignKey(
        "leads.Invoice",          
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="client_record"
    )
 
    def __str__(self):
        return f"Client {self.id} - {self.client_type}"
 
 
class NewClientProject(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
 
    project_name = models.CharField(max_length=255)
    total_budget = models.CharField(max_length=100)
    duration = models.CharField(max_length=100)
    manpower = models.CharField(max_length=100)
    expected_time = models.CharField(max_length=100)
    description = models.TextField()
 
    def __str__(self):
        return self.project_name
 
 
class ExperienceProject(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
 
    project_name = models.CharField(max_length=255)
    total_budget = models.CharField(max_length=100)
    duration = models.CharField(max_length=100)
    manpower = models.CharField(max_length=100)
    expected_time = models.CharField(max_length=100)
    description = models.TextField()
 
    def __str__(self):
        return self.project_name
 
 
class PreviousExperienceProject(models.Model):
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
 
    project_name = models.CharField(max_length=255)
    company_name = models.CharField(max_length=255)
    total_budget = models.CharField(max_length=100)
    duration = models.CharField(max_length=100)
    manpower = models.CharField(max_length=100)
    expected_time = models.CharField(max_length=100)
    finished_time = models.CharField(max_length=100)
    description = models.TextField()
 
    def __str__(self):
        return f"{self.project_name} - {self.company_name}"
 


class Feedback(models.Model):

    FEEDBACK_TYPE_CHOICES = [
        ('general', 'General'),
        ('complaint', 'Complaint'),
        ('suggestion', 'Suggestion'),
        ('appreciation', 'Appreciation'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('reviewed', 'Reviewed'),
        ('resolved', 'Resolved'),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    feedback_type = models.CharField(max_length=20, choices=FEEDBACK_TYPE_CHOICES)
    subject = models.CharField(max_length=200)
    message = models.TextField()

    rating = models.IntegerField(null=True, blank=True)
    is_anonymous = models.BooleanField(default=False)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')

    admin_reply = models.TextField(null=True, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.subject} - {self.employee}"