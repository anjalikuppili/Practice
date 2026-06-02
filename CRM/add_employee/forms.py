from django import forms
from .models import Employee, NotificationSetting, Holiday
from leaves.models import Leave
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import authenticate

class EmployeeInfoForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ['first_name', 'last_name', 'email', 'designation', 'password']
        widgets = {
            'password': forms.PasswordInput(),
        }

class EmployeeOfficialInfoForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ['employee_code', 'job_title', 'employee_type','role', 'department',
                 'employee_manager', 'location', 'assigned_shift',
                 'notification_to_own', 'notification_to_manager', 'notification_to_admin']

class PersonalInfoForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ['address1', 'address2', 'country', 'state', 'city', 'zip_code',
                 'mobile_number', 'emergency_contact', 'gender']

class DatesForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ['join_date', 'termination_date', 'date_of_birth',
                 'electronic_signature', 'employee_language']
        widgets = {
            'join_date': forms.DateInput(attrs={'type': 'date'}),
            'termination_date': forms.DateInput(attrs={'type': 'date'}),
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
        }

class PayrollForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ['basic_salary', 'hra', 'conveyance_allowance',
                 'medical_allowance', 'other_allowance', 'bonus',
                 'uan_number', 'bank_name', 'account_number', 'esi_number']

class LeaveForm(forms.ModelForm):
    class Meta:
        model = Leave
        fields = ['leave_name', 'short_code', 'number_of_leaves']


class NotificationForm(forms.ModelForm):
    class Meta:
        model = NotificationSetting
        fields = ['notification_to_own', 'notification_to_manager', 'notification_to_admin']

class EmployeeUpdateForm(forms.ModelForm):
    class Meta:
        model = Employee
        exclude = ['user', 'employee_code']  # Cannot change employee code
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Add Bootstrap classes to form fields
        for field in self.fields:
            self.fields[field].widget.attrs.update({'class': 'form-control'})


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ['start_date', 'end_date', 'holiday_name', 'num_days']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'holiday_name': forms.TextInput(attrs={'class': 'form-control'}),
            'num_days': forms.NumberInput(attrs={'class': 'form-control'}),
        }

class CustomAuthenticationForm(AuthenticationForm):
    captured_image = forms.CharField(widget=forms.HiddenInput(), required=False)

    def clean(self):
        username = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")
        captured = self.cleaned_data.get("captured_image")
        user = authenticate(self.request, username=username, password=password, captured_image=captured)
        if user is None:
            raise forms.ValidationError("Invalid credentials or face mismatch")
        self.confirm_login_allowed(user)
        self.user_cache = user
        return self.cleaned_data
