import logging
from datetime import timedelta

from django.contrib.auth import logout
from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils import timezone

from dashboard_base.models import UserLoginHistory
from .models import Token


logger = logging.getLogger(__name__)


class TokenExpirationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        try:
            # ✅ Skip if not logged in
            if not request.user.is_authenticated:
                return self.get_response(request)

            # ✅ Skip specific paths
            SKIP_PATHS = (
                "/login/",
                "/logout/",
                "/static/",
                "/media/",
                "/update-activity/",
                "/get_notifications/",
                "/dashboard-data-api/",
                "/.well-known/",
            )

            if request.path.startswith(SKIP_PATHS):
                return self.get_response(request)

            if settings.DEBUG and not request.user.is_authenticated:
                return self.get_response(request)

            # Get token from session
            token_value = request.session.get("auth_token")

            if not token_value:
                return self.get_response(request)

            # ============================
            # STEP 1: Check session cache
            # ============================
            token_valid_until = request.session.get("token_valid_until")

            if token_valid_until and timezone.now().timestamp() < token_valid_until:
                return self.get_response(request)

            # ============================
            # STEP 2: DB check (only if needed)
            # ============================
            token = Token.objects.filter(token=token_value).select_related("user").first()

            #  INVALID TOKEN
            if not token or token.user != request.user:
                request.session.pop("auth_token", None)
                request.session.pop("token_valid_until", None)
                return redirect("/login/?reason=invalid")

            # EXPIRED TOKEN
            if token.is_expired():
                history = UserLoginHistory.objects.filter(
                    user=request.user,
                    logout_time__isnull=True
                ).last()

                if history:
                    history.logout_time = timezone.now()
                    history.logout_reason = "expired"
                    history.save()

                request.session.pop("auth_token", None)
                request.session.pop("token_valid_until", None)

                Token.objects.filter(pk=token.pk).delete()

                if request.user.is_authenticated:
                    logout(request)

                if request.headers.get("x-requested-with") == "XMLHttpRequest":
                    return JsonResponse({"error": "Token expired"}, status=401)

                return redirect("/login/?reason=expired")

            # ============================
            # STEP 3: Cache for 60 seconds
            # ============================
            request.session["token_valid_until"] = (
                timezone.now() + timedelta(seconds=60)
            ).timestamp()

        except Exception:
            logger.exception("Token middleware error")

        return self.get_response(request)