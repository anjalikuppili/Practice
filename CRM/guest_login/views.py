from django.shortcuts import render


# ---------------------------------------------------------------------------
# Helper — role-based dashboard URL (single source of truth)
# ---------------------------------------------------------------------------
def get_dashboard_url(user):
    mapping = {
        'admin': '/dashboard',
        'employee': '/emp_dashboard',
        'tele_caller': '/telecaller-dashboard',
        'trainee': '/trainee_dashboard',
    }
    return mapping.get(getattr(user, 'role', None), '/')


# ---------------------------------------------------------------------------
# Guest views
# ---------------------------------------------------------------------------
def _guest_ctx(request):
    """Return base context shared by all guest views."""
    return {
        'crm_return_url': get_dashboard_url(request.user) if request.user.is_authenticated else '/',
    }


def home(request):
    return render(request, 'home.html', _guest_ctx(request))

def pricing(request):
    return render(request, 'pricing.html', _guest_ctx(request))

def signin(request):
    return render(request, 'signin.html', _guest_ctx(request))

def signup(request):
    return render(request, 'signup.html', _guest_ctx(request))

def customer_content(request):
    return render(request, 'customer_content.html', _guest_ctx(request))

def admin_content(request):
    return render(request, 'admin_content.html', _guest_ctx(request))

def show_case(request):
    back_url = get_dashboard_url(request.user) if request.user.is_authenticated else '/'
    return render(request, 'crm_showcase.html', {'back_url': back_url})

