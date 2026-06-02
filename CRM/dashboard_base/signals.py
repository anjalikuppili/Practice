from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils.timezone import now
from .models import Employee

@receiver(user_logged_in)
def update_last_login_time(sender, request, user, **kwargs):
    if isinstance(user, Employee):
        # Update the `last_login_time` with the current `last_login`
        if user.last_login:  # Ensure it's not the first login
            user.last_login_time = user.last_login
        user.save()