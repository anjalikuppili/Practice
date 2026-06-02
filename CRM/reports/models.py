from django.db import models
from add_employee.models import Employee,Department,Shift

class Employee_Attendance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)  
    department = models.ForeignKey(Department, on_delete=models.CASCADE) 
    shift = models.ForeignKey(Shift, on_delete=models.SET_NULL, null=True, blank=True)  
    date = models.DateField()
    in_time = models.TimeField()
    out_time = models.TimeField()
    work_in_hours = models.CharField(max_length=10)
    remarks = models.TextField(blank=True, null=True)
    
    def __str__(self):
        return f"{self.employee.first_name} - {self.work_in_hours}"





