from django.db import models
from add_employee.models import Employee
from django.db import models
from django.utils import timezone
from tasks.models import Project
from client.models import Client
 

 
class Lead(models.Model):
 
    STATUS_CHOICES = [
        ('Interested', 'Interested'),
        ('Follow-up', 'Follow-up'),
        ('Not Interested', 'Not Interested'),
        ('Closed', 'Closed'),
    ]
 
    SOURCE_CHOICES = [
        ('Facebook', 'Facebook'),
        ('Website', 'Website'),
        ('Instagram', 'Instagram'),
        ('Direct Enquiry', 'Direct Enquiry'),
        ('Indirect Enquiry', 'Indirect Enquiry'),
        ('Whatsapp', 'Whatsapp'),
        ('Referral', 'Referral'),
        ('Digital Marketing', 'Digital Marketing'),
        ('Indeed', 'Indeed'),
        ('LinkedIn', 'LinkedIn'),
        ('Others', 'Others'),
    ]
 
    SERVICE_CHOICES = [
        ('Development', 'Development'),
        ('Technology', 'Technology'),
        ('Training', 'Training'),
        ('Course', 'Course'),
        ('Marketing', 'Marketing'),
        
    ]
 
    PRIORITY_CHOICES = [
        ('High', 'High'),
        ('Medium', 'Medium'),
        ('Low', 'Low'),
    ]
 
    LEAD_TYPE_CHOICES = [
        ("client", "Client"),
        ("student", "Student"),
        ("graduate", "Graduate"),    
    ]
    YEAR_CHOICES = [(str(year), str(year)) for year in range(2020, timezone.now().year + 5)]
 
    # ================= BASIC INFO =================
    employee_code = models.CharField(max_length=50, null=True, blank=True)
    lead_type = models.CharField(max_length=20, choices=LEAD_TYPE_CHOICES, default="client")
    lead_name = models.CharField(max_length=100, null=True, blank=True)
 
    # ================= CLIENT DETAILS =================
    client_name = models.CharField(max_length=100, null=True, blank=True)
    client_mail = models.EmailField(max_length=100, null=True, blank=True)
    client_number = models.CharField(max_length=15, null=True, blank=True)
    client_educational_details = models.CharField(max_length=25, null=True, blank=True)
    client_call_type = models.CharField(max_length=25, null=True, blank=True)
 
    client_course_interested = models.CharField(max_length=30, null=True, blank=True)
    grad_course_interested = models.CharField(max_length=30, null=True, blank=True)
    city = models.CharField(max_length=100, null=True, blank=True)
    branch = models.CharField(max_length=100, null=True, blank=True)

    #other_source = models.CharField(max_length=100, null=True, blank=True)


    #other 
 
    #  STATUS 
    source = models.CharField(max_length=50, choices=SOURCE_CHOICES, null=True, blank=True)
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default="Interested")
 
    service_interested = models.CharField(
        max_length=100,
        choices=SERVICE_CHOICES,  
        null=True,
        blank=True
    )
 
    contact_details = models.TextField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
 
    welcome_message = models.CharField(max_length=20, default='Not Sent')
 
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='Medium')
    passedout_year = models.CharField(max_length=4, choices=YEAR_CHOICES, null=True, blank=True)


    
    next_followup = models.DateField(null=True, blank=True)
 
    # ================= RELATIONS =================
    employee = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_leads",
        db_index=True
    )
 
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leads",
        db_index=True
    )
 
    created_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_leads",
        db_index=True
    )
 
    invoice = models.ForeignKey(
        "Invoice",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="linked_leads"  
    )
 
    # ================= CONVERSION =================
    is_converted = models.BooleanField(default=False)
    converted_at = models.DateTimeField(null=True, blank=True)
 
    # ================= TIMESTAMPS =================
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["lead_type"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["created_by", "lead_type"]),
            models.Index(fields=["created_by", "status"]),
            models.Index(fields=["created_at", "lead_type"]),
            models.Index(fields=["priority", "status"]),
            
        ]
 
    def __str__(self):
        return f"{self.client_name or 'Lead'} ({self.lead_type})"
 
 


 
class LeadChat(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="chats")
    sender = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="sent_messages")
    receiver = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="received_messages")
    message = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
 
    class Meta:
        ordering = ['timestamp']
 
    def __str__(self):
        return f"Chat on {self.lead.lead_name} - {self.sender} to {self.receiver}"
   
from decimal import Decimal

from django.utils import timezone

class Invoice(models.Model):

    PAYMENT_CHOICES = [
        ("Paid", "Paid"),
        ("Partly Paid", "Partly Paid"),
        ("Not Paid", "Not Paid"),
    ]

    INVOICE_TYPES = [
        ("Project", "Project"),
        ("Service", "Service"),
        ("Product", "Product"),
    ]

    PAYMENT_INSTALLMENTS = [
        ("FULL", "Full Payment"),
        ("I1", "Installment 1"),
        ("I2", "Installment 2"),
        ("I3", "Installment 3"),
        ("I4", "Installment 4"),
    ]

    invoice_number = models.CharField(max_length=20, unique=True)

    # Legacy (don’t rely on these anymore)
    reference_number = models.CharField(max_length=100, null=True, blank=True)
    payment_mode = models.CharField(max_length=50, null=True, blank=True)

    invoice_type = models.CharField(max_length=50, choices=INVOICE_TYPES, default="Project")
    client_educational_details = models.CharField(max_length=25, null=True, blank=True)

    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")
    lead = models.ForeignKey(Lead, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")
    assigned_to = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_invoices")

    approval_status = models.CharField(
        max_length=20,
        choices=[("Pending", "Pending"), ("Approved", "Approved"), ("Rejected", "Rejected")],
        default="Pending"
    )

    payment_installment = models.CharField(max_length=10, choices=PAYMENT_INSTALLMENTS, default="FULL")
    rejection_remark = models.TextField(null=True, blank=True)

    client_name = models.CharField(max_length=255)
    client_email = models.EmailField()
    client_phone = models.CharField(max_length=20, null=True, blank=True)

    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pending_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    payment_status = models.CharField(max_length=20, choices=PAYMENT_CHOICES, default="Not Paid")
    branch = models.CharField(max_length=100, null=True, blank=True)

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        total = self.total_amount or Decimal("0.00")
        paid = self.paid_amount or Decimal("0.00")
        self.pending_amount = total - paid
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Invoice #{self.invoice_number} - {self.client_name}"
    

    
#-------------------------

class InvoicePayment(models.Model):
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="payments"
    )

    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_mode = models.CharField(max_length=50, null=True, blank=True)
    reference_number = models.CharField(max_length=100, null=True, blank=True)

    created_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    transaction_time = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.invoice.invoice_number} - {self.amount}"


#----------------