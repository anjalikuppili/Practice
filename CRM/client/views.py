from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from .models import Client, NewClientProject, ExperienceProject, PreviousExperienceProject
from leads.models import Invoice
@login_required
def client(request):

    if request.method == "POST":

        client_type = request.POST.get("client_type")
        invoice_id = request.POST.get("invoice_id")
        lead_id = request.POST.get("lead_id")  # hidden field (optional, if coming from leads)

        # ---- normalize client_type ----
        if client_type not in ["new", "experience"]:
            client_type = "new"

        # ---- safe invoice fetch ----
        invoice = Invoice.objects.filter(id=invoice_id).first() if invoice_id else None

        # ---- safe lead fetch ----
        lead = Lead.objects.filter(id=lead_id).first() if lead_id else None

        from django.contrib import messages

        if invoice:
            if Client.objects.filter(invoice=invoice).exists():
                messages.warning(request, "Client already exists for this invoice")
                return redirect("client")

        # ---- create client ----
        client = Client.objects.create(
            client_type=client_type,
            invoice=invoice,
            lead=lead
        )

        # ---- link invoice back ----
        if invoice:
            invoice.client = client
            invoice.save(update_fields=["client"])

        # ---- mark lead converted ----
        if lead:
            lead.is_converted = True
            lead.converted_at = timezone.now()
            lead.invoice = invoice
            lead.save(update_fields=["is_converted", "converted_at", "invoice"])

        # ---- NEW CLIENT ----
        if client_type == "new":

            NewClientProject.objects.create(
                client=client,
                project_name=request.POST.get("project_name", ""),
                total_budget=request.POST.get("total_budget", ""),
                duration=request.POST.get("duration", ""),
                manpower=request.POST.get("manpower", ""),
                expected_time=request.POST.get("expected_time", ""),
                description=request.POST.get("description", ""),
            )

        # ---- EXPERIENCE CLIENT ----
        elif client_type == "experience":

            ExperienceProject.objects.create(
                client=client,
                project_name=request.POST.get("exp_project_name", ""),
                total_budget=request.POST.get("exp_total_budget", ""),
                duration=request.POST.get("exp_duration", ""),
                manpower=request.POST.get("exp_manpower", ""),
                expected_time=request.POST.get("exp_expected_time", ""),
                description=request.POST.get("exp_description", ""),
            )

            # ---- previous projects (safe zip) ----
            names = request.POST.getlist("prev_project_name[]")
            companies = request.POST.getlist("prev_company_name[]")
            budgets = request.POST.getlist("prev_total_budget[]")
            durations = request.POST.getlist("prev_duration[]")
            manpower = request.POST.getlist("prev_manpower[]")
            expected = request.POST.getlist("prev_expected[]")
            finished = request.POST.getlist("prev_finished[]")
            descriptions = request.POST.getlist("prev_description[]")

            rows = zip(names, companies, budgets, durations, manpower, expected, finished, descriptions)

            for name, comp, bud, dur, man, exp, fin, desc in rows:
                if name.strip():
                    PreviousExperienceProject.objects.create(
                        client=client,
                        project_name=name,
                        company_name=comp,
                        total_budget=bud,
                        duration=dur,
                        manpower=man,
                        expected_time=exp,
                        finished_time=fin,
                        description=desc
                    )

        return redirect("client")

    # ---- LIST VIEW ----
    filter_type = request.GET.get("type", "all")

    clients = Client.objects.select_related("invoice", "lead").order_by("-id")

    if filter_type in ["new", "experience"]:
        clients = clients.filter(client_type=filter_type)

    invoices = Invoice.objects.filter(approval_status="Approved")


    # ---- COUNTS ----
    all_count = Client.objects.count()
    new_count = Client.objects.filter(client_type="new").count()
    experience_count = Client.objects.filter(client_type="experience").count()

    return render(request, "client.html", {
        "clients": clients,
        "filter_type": filter_type,
        "invoices": invoices,
        "all_count": all_count,
        "new_count": new_count,
        "experience_count": experience_count

    })


@login_required
def client_projects(request):
    emp = request.user  

    invoices = Invoice.objects.filter(
        assigned_to=emp
    )

    return render(request, "client_projects.html", {"invoices": invoices})



@login_required
def approve_invoice(request, invoice_id):
    inv = get_object_or_404(Invoice, id=invoice_id)
    inv.approval_status = "Approved"
    inv.save()
    return redirect("client_projects")
 
 
@login_required
def reject_invoice(request, invoice_id):
    if request.method == "POST":
        remark = request.POST.get("remark")
 
        inv = get_object_or_404(Invoice, id=invoice_id)
        inv.approval_status = "Rejected"
        inv.rejection_remark = remark
        inv.save()
 
    return redirect("client_projects")
 

def get_experience_client(request, client_id):
    client = Client.objects.get(id=client_id)
 
    # Get linked invoice
    inv = Invoice.objects.filter(client=client).first()
 
    main = client.experienceproject_set.first()
    previous = list(client.previousexperienceproject_set.values())
 
    return JsonResponse({
        "client_name": inv.client_name if inv else "",
        "client_email": inv.client_email if inv else "",
        "client_phone": inv.client_phone if inv else "",
 
        "main": main and {
            "project_name": main.project_name,
            "total_budget": main.total_budget,
            "duration": main.duration,
            "manpower": main.manpower,
            "expected_time": main.expected_time,
            "description": main.description,
        },
 
        "previous": previous
    })
 

 
def get_new_client(request, client_id):
    client = Client.objects.get(id=client_id)
 
    inv = Invoice.objects.filter(client=client).first()
    p = client.newclientproject_set.first()
 
    return JsonResponse({
        "client_name": inv.client_name if inv else "",
        "client_email": inv.client_email if inv else "",
        "client_phone": inv.client_phone if inv else "",
 
        "project_name": p.project_name,
        "total_budget": p.total_budget,
        "duration": p.duration,
        "manpower": p.manpower,
        "expected_time": p.expected_time,
        "description": p.description,
    })
 


#=============FEEDBACK SETUP =========
from django.shortcuts import render, redirect
from .models import Feedback
from django.utils import timezone
from django.contrib import messages


def submit_feedback(request):
    if not request.user.is_authenticated:
        return redirect('login')

    if request.method == "POST":
        feedback_type = request.POST.get("feedback_type")
        message_text = request.POST.get("message")
        rating = request.POST.get("rating")
        is_anonymous = request.POST.get("is_anonymous") == "on"

        try:
            rating_value = int(rating) if rating else None
        except (TypeError, ValueError):
            rating_value = None

        Feedback.objects.create(
            employee=request.user,
            feedback_type=feedback_type or "general",
            subject="User Feedback",
            message=message_text or "",
            rating=rating_value,
            is_anonymous=is_anonymous
        )
        messages.success(request, "feedback_sent")
        return redirect("submit_feedback")

    return render(request, "submit_feedback.html")



def admin_feedback_list(request):
    if not request.user.is_authenticated or request.user.role != "admin":
        return redirect('login')

    feedbacks = Feedback.objects.all().order_by('-created_at')
    print("User:", request.user)
    print("Authenticated:", request.user.is_authenticated)
    print("Role:", request.user.role)

    return render(request, "feedback_list.html", {
        "feedbacks": feedbacks
    })

def leave_policy(request):
    return render(request, "leave_policy.html")