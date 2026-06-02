from datetime import date
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from add_employee.models import Employee
from payroll.models import PayrollEditable


class PayrollVersionConsistencyTests(TestCase):
    def setUp(self):
        self.admin = Employee.objects.create_user(
            email="admin@example.com",
            password="password123",
            first_name="Admin",
            last_name="User",
            role="admin",
            employee_code="ADM001",
        )
        self.employee = Employee.objects.create_user(
            email="employee@example.com",
            password="password123",
            first_name="John",
            last_name="Doe",
            role="employee",
            employee_code="EMP001",
            join_date=date(2026, 1, 1),
            basic_salary="832892.00",
            hra="1200.00",
            conveyance_allowance="800.00",
            medical_allowance="500.00",
            other_allowance="300.00",
        )
        self.pay_period_month = date(2026, 4, 1)
        self.client.force_login(self.admin)

    @patch("payroll.views.attendance_summary", return_value={
        "total_working": 22,
        "leaves": 0,
        "lap_days": 0,
        "present_days": 22,
    })
    @patch("payroll.views.get_paid_leave_summary", return_value={"paid_used_this_month": 0})
    @patch("payroll.views.get_monthly_approved_leaves", return_value=0)
    def test_payslip_detail_renders_active_payroll_basic_only(
        self,
        _mock_monthly_leaves,
        _mock_paid_leave_summary,
        _mock_attendance,
    ):
        PayrollEditable.objects.create(
            employee=self.employee,
            pay_period_month=self.pay_period_month,
            pay_period="Pay Slip for Apr 2026",
            version=1,
            is_active=False,
            basic="832892.00",
            hra="1200.00",
        )
        PayrollEditable.objects.create(
            employee=self.employee,
            pay_period_month=self.pay_period_month,
            pay_period="Pay Slip for Apr 2026",
            version=2,
            is_active=True,
            basic="10000.00",
            hra="1200.00",
            conveyance_allowance="800.00",
            medical_allowance="500.00",
            other_allowance="300.00",
        )

        response = self.client.get(
            reverse("payslip_detail", args=[self.employee.id]),
            {"month": "2026-04"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="basic" value="10000.00"', html=False)
        self.assertNotContains(response, 'name="basic" value="832892.00"', html=False)

    @patch("payroll.views.attendance_summary", return_value={
        "total_working": 22,
        "leaves": 0,
        "lap_days": 0,
        "present_days": 22,
    })
    def test_payroll_list_download_link_points_to_active_payroll(self, _mock_attendance):
        inactive_payroll = PayrollEditable.objects.create(
            employee=self.employee,
            pay_period_month=self.pay_period_month,
            pay_period="Pay Slip for Apr 2026",
            version=1,
            is_active=False,
            basic="832892.00",
        )
        active_payroll = PayrollEditable.objects.create(
            employee=self.employee,
            pay_period_month=self.pay_period_month,
            pay_period="Pay Slip for Apr 2026",
            version=2,
            is_active=True,
            basic="10000.00",
        )

        response = self.client.get(reverse("payroll_list"), {"month": "2026-04"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("download_payslip_pdf", args=[active_payroll.id]),
            html=False,
        )
        self.assertNotContains(
            response,
            reverse("download_payslip_pdf", args=[inactive_payroll.id]),
            html=False,
        )

    @patch("payroll.views.attendance_summary", return_value={
        "total_working": 22,
        "leaves": 0,
        "lap_days": 0,
        "present_days": 22,
    })
    @patch("payroll.views.get_paid_leave_summary", return_value={"paid_used_this_month": 0})
    @patch("payroll.views.get_monthly_approved_leaves", return_value=0)
    def test_payslip_detail_post_requires_full_payload(
        self,
        _mock_monthly_leaves,
        _mock_paid_leave_summary,
        _mock_attendance,
    ):
        PayrollEditable.objects.create(
            employee=self.employee,
            pay_period_month=self.pay_period_month,
            pay_period="Pay Slip for Apr 2026",
            version=2,
            is_active=True,
            basic="10000.00",
        )

        response = self.client.post(
            reverse("payslip_detail", args=[self.employee.id]) + "?month=2026-04",
            {
                "pay_period": "2026-04",
                "basic": "10000.00",
            },
        )

        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "Missing payroll fields", status_code=500)