from django import forms
from add_employee.models import Employee

class AttendanceFilterForm(forms.Form):
    employee_code = forms.CharField(max_length=50, required=False, label="Employee Code")
    employee_name = forms.CharField(max_length=100, required=False, label="Employee Name")
    start_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), required=True)
    end_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}), required=True)
