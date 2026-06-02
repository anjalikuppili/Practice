from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from leaves.models import Leave
from .models import LeaveSummary
from django.http import HttpResponse
from django.template.response import TemplateResponse
from django.db.models import Count
import requests, json
from django.shortcuts import render
from django.http import JsonResponse


@login_required
def leave_summary_view(request):
    user = request.user

    leaves = Leave.objects.filter(employee=user)

    for leave in leaves:
        if leave.start_date and leave.end_date:
            leave._total_days = (leave.end_date - leave.start_date).days + 1
        else:
            leave._total_days = 0

    leave_counts = leaves.values('leave_type').annotate(count=Count('id'))

    leave_counts_dict = {
        'Sick': 0,
        'Casual': 0,
        'Annual': 0,
        'Maternity': 0,
        'Paternity': 0,
        'Unpaid': 0,
        'Study': 0,
        'Other': 0
    }

    for lc in leave_counts:
        leave_type = lc['leave_type'].capitalize()
        if leave_type in leave_counts_dict:
            leave_counts_dict[leave_type] = lc['count']

    approved = leaves.filter(status='approved').count()
    rejected = leaves.filter(status='rejected').count()
    pending = leaves.filter(status='pending').count()

    context = {
        'leaves': leaves,
        'leave_counts': leave_counts_dict,
        'approved': approved,
        'rejected': rejected,
        'pending': pending,
    }

    return TemplateResponse(request, "leave_details.html", context)

