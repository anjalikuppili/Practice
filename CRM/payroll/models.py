from django.db import models
from add_employee.models import Employee, Department
from decimal import Decimal
from django.utils.timezone import now

 
class PayrollEditable(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="payrolls")
    company_name = models.CharField(max_length=255, default="COMPANY NAME")
    office_address = models.TextField(default="OFFICE ADDRESS")
    pay_period = models.CharField(max_length=50, default="PAY SLIP FOR OCT 2024")
    pay_period_month = models.DateField(db_index=True)  
   
    # Earnings
    earning_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    basic = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    hra = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    conveyance_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    medical_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    other_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    total_fixed = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    total_earnings = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    net_salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
  
    # Account Details
    bank_name = models.CharField(max_length=100, null=True, blank=True)
    account_number = models.CharField(max_length=30, null=True, blank=True)
    ifsc_code = models.CharField(max_length=20, null=True, blank=True)
    uan_number = models.CharField(max_length=20, null=True, blank=True)
    esi_number = models.CharField(max_length=50, null=True, blank=True) 
 
    # Deductions
    pf = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    esi = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    pt = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    it = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    other_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    total_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
 
    updated_at = models.DateTimeField(auto_now=True)

    # Versioning fields 
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True, db_index=True)
    is_locked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    
    early_logout_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    leave_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0)


 
    class Meta:
        pass
       
 
    def save(self, *args, **kwargs):
        #earnings
        self.total_fixed = sum([
            self.basic or Decimal('0.00'),
            self.hra or Decimal('0.00'),
            self.conveyance_allowance or Decimal('0.00'),
            self.medical_allowance or Decimal('0.00'),
            self.other_allowance or Decimal('0.00'),

        ], Decimal('0.00'))  

        self.total_earnings = self.total_fixed 
        


        #deductions
        self.total_deductions = sum([
            self.pf or Decimal('0.00'),
            self.esi or Decimal('0.00'),
            self.pt or Decimal('0.00'),
            self.it or Decimal('0.00'),
            self.other_deductions or Decimal('0.00'),
            self.early_logout_deductions or Decimal('0.00'),
            self.leave_deductions or Decimal('0.00'),

        ], Decimal('0.00'))  

        #net_salary
        self.net_salary = self.total_fixed - self.total_deductions

        super().save(*args, **kwargs)

 
 
class Salary(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    #department = models.ForeignKey(Department, on_delete=models.CASCADE)
    month = models.CharField(max_length=50, default="March")
 
    salary_choices = [
        ('CREDITED', 'CREDITED'),
        ('PENDING', 'PENDING'),
    ]
    salary_status = models.CharField(max_length=20, choices=salary_choices)
    class Meta:
        unique_together = ('employee', 'month')
    def __str__(self):
        return f"{self.employee} - {self.month} - {self.salary_status}"
 
    @property
    def status_class(self):
        return "status-credited" if self.salary_status == "CREDITED" else "status-pending "
 
 