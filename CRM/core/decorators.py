from functools import wraps
from django.shortcuts import render


def admin_required(view_func):

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):

        # User not logged in
        if not request.user.is_authenticated:
            return render(
                request,
                "core/access_denied.html",
                status=403
            )

        # Safe normalized role check
        user_role = (request.user.role or "").strip().lower()

        # Block non-admin users
        if user_role != "admin":
            return render(
                request,
                "core/access_denied.html",
                status=403
            )

        # Allow access
        return view_func(request, *args, **kwargs)

    return wrapper