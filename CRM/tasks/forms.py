from django import forms
from .models import Task,Project
from add_employee.models import Employee, Department

class ProjectForm(forms.ModelForm):
    employee_manager = forms.ModelChoiceField(
        queryset = Employee.objects.filter(role__in=["Manager", "Admin"]),

        widget=forms.Select(attrs={'class': 'form-select'}),
        label="Manager Name",
        empty_label="--Select Manager--"
    )
    status = forms.ChoiceField(
        choices=[("", "--Select Status--"),("Not Started", "Not Started"),
                 ("Inprogress", "Inprogress"),("Completed", "Completed")],
        widget=forms.Select(attrs={'class': 'form-control'})
    )


    priority = forms.ChoiceField(
        choices=[("", "--Select Priority--"),("Low", "Low"),
                 ("Medium", "Medium"),("High", "High")],
        widget=forms.Select(attrs={'class': 'form-control'})
    )
   
    class Meta:
        model = Project
        fields = ["project_name", "employee_manager", "department", "start_date", "end_date", "priority", "status", "remarks"]
        widgets = {
            "project_name": forms.TextInput(attrs={"class": "form-control", 'placeholder': 'Enter Project Name'}),
            "department": forms.Select(attrs={"class": "form-control"}),
            "start_date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "end_date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "remarks": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }
 
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].empty_label = "--Select Department--"
 


 