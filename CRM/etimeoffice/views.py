from datetime import timedelta, datetime
from django.core.paginator import Paginator
from django.shortcuts import render
from django.http import JsonResponse
from django.utils import timezone
from etimeoffice.context_processors import inout_punch_context


def inout_punch_data(request):
    search_query = request.GET.get('search', '').lower()
    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')
    page_number = request.GET.get('page', 1)

    # Handle date defaults (last 7 days)
    if not from_date or not to_date:
        today = timezone.now().date()
        from_date = (today - timedelta(days=7)).strftime('%d/%m/%Y')
        to_date = today.strftime('%d/%m/%Y')
    else:
        try:
            from_date = datetime.strptime(from_date, '%Y-%m-%d').strftime('%d/%m/%Y')
            to_date = datetime.strptime(to_date, '%Y-%m-%d').strftime('%d/%m/%Y')
        except Exception:
            pass

    try:
        # 🔥 CENTRALIZED API CALL
        request.GET = request.GET.copy()
        request.GET["from_date"] = from_date
        request.GET["to_date"] = to_date

        api_data = inout_punch_context(request)
        records = api_data.get("InOutPunchData", [])

    except Exception as e:
        return render(request, "inout_data.html", {"error": str(e)})

    # Search filter
    if search_query:
        records = [
            r for r in records
            if any(search_query in str(v).lower() for v in r.values())
        ]

    # Pagination
    paginator = Paginator(records, 10)
    page_obj = paginator.get_page(page_number)

    # AJAX support
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            "records": list(page_obj),
            "page": page_obj.number,
            "has_next": page_obj.has_next(),
            "has_previous": page_obj.has_previous(),
        })

    return render(request, "inout_data.html", {
        "page_obj": page_obj,
        "search_query": search_query,
        "from_date": datetime.strptime(from_date, '%d/%m/%Y').strftime('%Y-%m-%d'),
        "to_date": datetime.strptime(to_date, '%d/%m/%Y').strftime('%Y-%m-%d'),
    })