from django.db import models
from django.utils.timezone import now
from add_employee.models import Employee  # Ensure this is the correct import
 
class UserLoginHistory(models.Model):
    user = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='login_history')
    login_time = models.DateTimeField(default=now)  # IN time
    logout_time = models.DateTimeField(null=True, blank=True)  # OUT time
    session_date = models.DateField(auto_now_add=True)  # Stores the date of login
    logout_reason = models.CharField(
    max_length=20,
    choices=[
        ("manual","Manual"),
        ("idle","Idle"),
        ("expired","Expired")
    ],
    blank=True, null=True
        )
 
 
    def session_duration(self):
        if self.logout_time:
            return self.logout_time - self.login_time
        return None
 
    def __str__(self):
        return f"Login for {self.user.email} at {self.login_time}"  # Changed to `user.email`