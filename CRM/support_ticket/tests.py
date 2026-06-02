from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Ticket
from .views import TICKET_SUBMISSION_SESSION_KEY, TICKET_USED_SESSION_KEY


TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "support-ticket-tests",
    }
}


@override_settings(
    CACHES=TEST_CACHES,
    SESSION_ENGINE="django.contrib.sessions.backends.cache",
    SESSION_CACHE_ALIAS="default",
)
class CreateTicketIdempotencyTests(TestCase):
    def setUp(self):
        cache.clear()
        user_model = get_user_model()
        self.creator = user_model.objects.create_user(
            email="creator@example.com",
            password="testpass123",
            first_name="Creator",
            last_name="User",
            role="employee",
            mobile_number="9999999999",
        )
        self.assignee = user_model.objects.create_user(
            email="assignee@example.com",
            password="testpass123",
            first_name="Assigned",
            last_name="Member",
            role="employee",
            department="Support",
        )
        self.client.force_login(self.creator)
        self.create_url = reverse("create_ticket")
        self.list_url = reverse("ticket_list")

    def _get_submission_token(self):
        response = self.client.get(self.create_url)

        self.assertEqual(response.status_code, 200)
        token = response.context["submission_token"]
        self.assertTrue(token)
        self.assertIn(token, self.client.session[TICKET_SUBMISSION_SESSION_KEY])

        return token

    def _ticket_payload(self, submission_token):
        return {
            "submission_token": submission_token,
            "subject": "VPN issue",
            "category": "customer_support",
            "details": "Unable to connect to the VPN gateway.",
            "priority": "high",
            "assigned_to": str(self.assignee.id),
            "department": "",
            "location": "Chennai",
        }

    def test_get_request_issues_submission_token(self):
        token = self._get_submission_token()

        self.assertContains(self.client.get(self.create_url), 'name="submission_token"', html=False)
        self.assertTrue(token)

    def test_duplicate_post_with_same_token_creates_only_one_ticket(self):
        token = self._get_submission_token()
        payload = self._ticket_payload(token)

        with patch("support_ticket.views.notify_user"), patch(
            "support_ticket.views.resolve_notification_url",
            return_value=self.list_url,
        ):
            first_response = self.client.post(self.create_url, data=payload)
            second_response = self.client.post(self.create_url, data=payload)

        self.assertRedirects(first_response, self.list_url)
        self.assertRedirects(second_response, self.list_url)
        self.assertEqual(Ticket.objects.count(), 1)

        ticket = Ticket.objects.get()
        self.assertEqual(ticket.subject, "VPN issue")
        self.assertEqual(ticket.assigned_to, "Assigned Member")
        self.assertNotIn(token, self.client.session[TICKET_SUBMISSION_SESSION_KEY])
        self.assertIn(token, self.client.session[TICKET_USED_SESSION_KEY])

    def test_unknown_token_does_not_create_ticket(self):
        payload = self._ticket_payload("unknown-token")

        response = self.client.post(self.create_url, data=payload)

        self.assertRedirects(response, self.list_url)
        self.assertEqual(Ticket.objects.count(), 0)
