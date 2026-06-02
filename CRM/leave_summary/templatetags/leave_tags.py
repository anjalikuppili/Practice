
from django import template
from django.db.models import Count
from leaves.models import Leave

register = template.Library()

@register.simple_tag(takes_context=True)
def get_leave_counts(context):
    """
    Returns leave counts only for the currently logged-in user.
    """
    request = context.get('request')

    # If request or user is missing, return empty
    if not request or not request.user.is_authenticated:
        return {}

    user = request.user

    # ✅ Filter by the logged-in user
    leaves = Leave.objects.filter(employee=user)

    counts = leaves.values('leave_type').annotate(count=Count('id'))

    # Default dictionary of leave types
    leave_counts = {
        'Sick': 0,
        'Casual': 0,
        'Annual': 0,
        'Maternity': 0,
        'Patarnity': 0,
        'Unpaid': 0,
        'Study': 0,
        'Other': 0,
    }

    # Match database leave_type to expected dictionary keys
    for item in counts:
        leave_type = (item['leave_type'] or '').capitalize().strip()
        if leave_type in leave_counts:
            leave_counts[leave_type] = item['count']
        else:
            # Add unexpected leave types dynamically
            leave_counts[leave_type] = item['count']

    return leave_counts