from django.contrib.auth import logout
from django.shortcuts import render, redirect
from django.utils import timezone
from loginapp.models import Token
from django.http import JsonResponse
from django.utils.timezone import now
from django.dispatch import receiver
from django.contrib.auth.signals import user_logged_in
from add_employee.models import Employee
from dashboard_base.models import UserLoginHistory
from notifications.models import UserNotification
 
def dashboard(request):
    if not request.user.is_authenticated:
        return redirect('login')
    
    user = request.user
    
    # Count all unread notifications first
    unread_count = UserNotification.objects.filter(user=user, is_read=False).count()
 
    # Then get latest 5 notifications
    notifications = UserNotification.objects.filter(user=user).order_by('-created_at')[:5]
    
    context = {
        'user': user,
        'notifications': notifications,
        'unread_count': unread_count, 
    }
    return render(request, 'sidebar.html', context)



@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    if isinstance(user, Employee):
        today = now().date()

        # Find the last closed session for today to check for timer continuity
        last_closed_session = UserLoginHistory.objects.filter(
            user=user, session_date=today
        ).exclude(logout_time__isnull=True).order_by('-logout_time').first()

        # ALWAYS create a new login history record for this session
        new_login = UserLoginHistory.objects.create(user=user, login_time=now())

        if last_closed_session:
            # Continue cumulative timer from last logout
            request.session['login_time'] = last_closed_session.logout_time.isoformat()
        else:
            # Start fresh timer
            request.session['login_time'] = new_login.login_time.isoformat()
