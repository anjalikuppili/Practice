from email import message
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages
from loginapp.models import Token 
from add_employee.models import Employee, Department
from .models import Project,Task,Remark
from .forms import ProjectForm   
from notifications.firebase_init import send_push_notification
from notifications.models import DeviceToken
from notifications.utils import notify_user
from django.core.serializers.json import DjangoJSONEncoder
import json
from django.urls import reverse  
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.http import HttpResponseForbidden
from django.db.models import Count, Q
from datetime import timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from .models import TraineeTask
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from add_employee.models import Employee
from .models import Project, TraineeTask
from datetime import datetime
from datetime import date
from django.http import JsonResponse
import json
from django.shortcuts import get_object_or_404
from django.utils import timezone
#-----------------------------------------#
#trainee tasks
#-----------------------------------------#



@login_required
def add_trainee_task(request):
    user = request.user
    user_role = getattr(user, 'role', '').lower()

    # Limit projects (scalability safety)
    Projects = Project.objects.only('id', 'project_name')[:100]

    # Base queryset (build once + optimized)
    trainee_tasks = TraineeTask.objects.select_related('trainee', 'project')

    # Role-based filtering
    if user_role == 'admin':
        employees = Employee.objects.filter(role='trainee').only('id', 'first_name', 'last_name')
    else:
        employees = Employee.objects.none()
        trainee_tasks = trainee_tasks.filter(trainee=user)

    # Month filter (chained, not overwritten)
    month = request.GET.get("month")
    if month:
        from datetime import date

        year, month_num = map(int, month.split("-"))

        start_date = date(year, month_num, 1)

        if month_num == 12:
            end_date = date(year + 1, 1, 1)
        else:
            end_date = date(year, month_num + 1, 1)

        trainee_tasks = trainee_tasks.filter(
            start_date__gte=start_date,
            start_date__lt=end_date
        )

    # Final ordering + LIMIT (important)
    trainee_tasks = trainee_tasks.order_by('-id')[:100]

    if request.method == "POST":
        task_title = request.POST.get('task_title')
        task_module = request.POST.get('task_module')
        start_date = request.POST.get('start_date')
        due_date = request.POST.get('due_date')
        priority = request.POST.get('priority')
        remarks = request.POST.get('remarks')
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
        if len(task_title) > 255:
            return redirect(f"{request.path}?status=title_error")

        if not task_title or not start_date:
            return redirect(f"{request.path}?status=error")
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
  

        if user_role == 'trainee':
            trainee = user
        else:
            trainee_id = request.POST.get('trainee')
            trainee = get_object_or_404(Employee, id=trainee_id)

        project_id = request.POST.get('project')
        project = Project.objects.get(id=project_id) if project_id else None

        from django.db import transaction

        with transaction.atomic():
            task = TraineeTask.objects.create(
                task_title=task_title,
                task_module=task_module,
                trainee=trainee,
                start_date=start_date,
                due_date=due_date,
                priority=priority,
                remarks=remarks,
                project=project,
                file_upload=request.FILES.get("upload_file"),
            )

        import threading

        threading.Thread(
            target=notify_user,
            kwargs={
                "user": trainee,
                "title": "New Task Assigned",
                "message": f"A new task \"{task.task_title}\" has been assigned by {user}",
                "trainee_task": task
            }
        ).start()

        return redirect('add_trainee_task')

    return render(request, 'add_traineetasks.html', {
        'employees': employees,
        'trainee_tasks': trainee_tasks,
        'projects': Projects,
        "selected_month": month,
    })
   

@login_required
def trainee_tasks(request):
    user = request.user
    user_role = (user.role or '').lower()

    Projects = Project.objects.only('id', 'project_name')[:100]

    if user_role != 'trainee':
        return redirect('add_trainee_task')

    # INITIAL QUERYSET
    tasks = TraineeTask.objects.filter(
        trainee=user
    ).select_related('trainee', 'project').order_by('-id')

    selected_month = request.GET.get('month')

    if selected_month:
        try:
            from datetime import date

            year, month = map(int, selected_month.split("-"))

            start_date = date(year, month, 1)

            if month == 12:
                end_date = date(year + 1, 1, 1)
            else:
                end_date = date(year, month + 1, 1)

            tasks = tasks.filter(
                start_date__gte=start_date,
                start_date__lt=end_date
            )

        except ValueError:
            pass

    # APPLY LIMIT LAST
    tasks = tasks[:100]

    return render(request, "tasks_trainee.html", {
        'tasks': tasks,
        'projects': Projects,
        'selected_month': selected_month,
        'review_choices': TraineeTask.review_choices
    })


@login_required
def get_task_remarks(request, task_id):
    task = get_object_or_404(TraineeTask, id=task_id)

    remarks = task.remarks_data or {
        "admin": [],
        "trainee": []
    }

    return JsonResponse({
        "success": True,
        "remarks": remarks
    })

@login_required
def send_task_remark(request, task_id):
    task = get_object_or_404(TraineeTask, id=task_id)

    data = json.loads(request.body)
    role = request.user.role.lower()
    message = data.get("message", "").strip()

    if not message:
        return JsonResponse({"error": "Empty message"}, status=400)

    if not task.remarks_data:
        task.remarks_data = {
            "admin": [],
            "trainee": []
        }

    task.remarks_data[role].append({
        "message": message,
        "time": timezone.localtime().strftime("%d %b %Y %I:%M %p")
    })

    task.save()

    return JsonResponse({
        "success": True
    })


@login_required
def update_trainee_review(request, task_id):
    user = request.user

    if (user.role or '').lower() != 'trainee':
        return redirect('trainee_tasks')

    task = get_object_or_404(
        TraineeTask,
        id=task_id,
        trainee=user
    )

    if task.trainee_review == "Completed":
        return redirect('trainee_tasks')

    if request.method == "POST":
        review = request.POST.get("trainee_review")

        if review in dict(TraineeTask.review_choices):
            task.trainee_review = review

            if review == "Completed":
                task.completed_at = timezone.localtime()

            task.save()

    return redirect('trainee_tasks')






@login_required
def delete_trainee_task(request, task_id):

    task = get_object_or_404(TraineeTask, id=task_id)

    if (request.user.role or '').lower() != 'admin':
        return redirect('add_trainee_task')

    if request.method == "POST":
        task.delete()   #  auto deletes trainee notifications

    return redirect('add_trainee_task')





#-----------------------------------------#
#end of trainee tasks
#-----------------------------------------#


































#-----------------------------------------#
#-----------------------------------------#
#telecaller tasks
#-----------------------------------------#      
from django.shortcuts import get_object_or_404
from django.core.exceptions import PermissionDenied
from .models import TelecallerTask
from django.http import HttpResponseRedirect
from firebase_admin import messaging

 
@login_required
def add_telecaller_task(request):
    user = request.user
    Projects = Project.objects.only('id', 'project_name')[:100]  # Limit to 100 for performance

    telecallers = Employee.objects.filter(role="tele_caller").only("id", "first_name", "last_name")
    from django.db.models import Q

    search_query = request.GET.get('search', '')

    telecaller_tasks = TelecallerTask.objects.select_related("telecaller").order_by("-id")
    

    #  SEARCH FILTER
    if search_query:
        telecaller_tasks = telecaller_tasks.filter(
            Q(telecallertask_title__istartswith=search_query) |
            Q(priority__istartswith=search_query) |
            Q(telecaller_review__istartswith=search_query) |
            Q(telecaller__first_name__istartswith=search_query) |
            Q(telecaller__last_name__istartswith=search_query)
        )
    
    #month filter
    month = request.GET.get("month")

    if month:
        

        year, month_num = map(int, month.split("-"))

        start = datetime(year, month_num, 1)

        if month_num == 12:
            end = datetime(year + 1, 1, 1)
        else:
            end = datetime(year, month_num + 1, 1)

        telecaller_tasks = telecaller_tasks.filter(
            start_date__gte=start,
            start_date__lt=end
        )


    if request.method == "POST":
        try:
            telecallertask_title = request.POST.get("telecallertask_title")
            telecaller_id = request.POST.get("telecaller")
            start_date = request.POST.get("start_date")
            due_date = request.POST.get("due_date")
            priority = request.POST.get("priority")
            remarks = request.POST.get('remarks') 

            from django.core.exceptions import ValidationError

            telecaller_id = request.POST.get("telecaller")

            if not Employee.objects.filter(id=telecaller_id).exists():
                raise ValidationError("Invalid telecaller")
            project_id = request.POST.get('project')
            project = Project.objects.filter(id=project_id).first() if project_id else None

        
            task = TelecallerTask.objects.create(
                telecallertask_title=telecallertask_title,
                telecaller_id=telecaller_id,
                start_date=start_date,
                due_date=due_date,
                priority=priority,
                project_id=project_id,
                file_upload=request.FILES.get("upload_file"),
                remarks=remarks,
            ) 
               
            try:
                telecaller = Employee.objects.only("id", "first_name", "last_name").get(id=telecaller_id)

                notify_user(
                    user=telecaller,
                    title="New Task Assigned",
                    message=f"A new task \"{task.telecallertask_title}\" has been assigned by {user}",
                    telecaller_task=task
                )

            except Exception as notify_error:
                print("Notification failed:", notify_error)
                # ❗ Do NOT raise — just ignore
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
            return HttpResponseRedirect(reverse('add_telecaller_task') + '?status=success')
        except Exception as e:
                print(e)
                raise e
                return HttpResponseRedirect(reverse('add_telecaller_task') + '?status=error')
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
    return render(request, "add_telecallertasks.html", {
        "telecallers": telecallers,
        "telecaller_tasks": telecaller_tasks,
        'projects': Projects,
        "selected_month": month,
    })



@login_required
def telecaller_tasks(request):
    user = request.user

    tasks = TelecallerTask.objects.filter(
        telecaller=user
    ).select_related('project').order_by('-id')

    selected_month = request.GET.get('month')

    if selected_month:
        try:

            year, month = map(int, selected_month.split("-"))

            start_date = date(year, month, 1)

            if month == 12:
                end_date = date(year + 1, 1, 1)
            else:
                end_date = date(year, month + 1, 1)

            tasks = tasks.filter(
                start_date__gte=start_date,
                start_date__lt=end_date
            )

        except ValueError:
            pass

    return render(request, "tasks_telecaller.html", {
        'tasks': tasks,
        'review_choices': TelecallerTask.review_choices,
        'selected_month': selected_month
    })

    
@login_required
def update_telecaller_review(request, task_id):
    user = request.user

    if (user.role or '').lower().strip() != 'tele_caller':
        return redirect('telecaller_tasks')

    task = get_object_or_404(
        TelecallerTask,
        id=task_id,
        telecaller=user
    )

    if request.method == "POST":
        review = request.POST.get("telecaller_review")

        if review in dict(TelecallerTask.review_choices):
            task.telecaller_review = review
            task.save()

    return redirect('telecaller_tasks')

   
@login_required
def delete_telecaller_task(request, task_id):
    task = get_object_or_404(TelecallerTask, id=task_id)
    if (request.user.role or '').lower() != 'admin':
        return redirect('add_telecaller_task')
    if request.method == "POST":
        task.delete()   #  auto deletes trainee notifications
    return redirect('add_telecaller_task')



#-----------------------------------------#
#end of telecaller tasks
#-----------------------------------------#





def add_project(request):

    if request.method == "POST":
        form = ProjectForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("project_list")
        else:
            print("FORM ERRORS:", form.errors)
            messages.error(request, "Please fix the errors below.")
    else:
        form = ProjectForm()

    context = {
        'form': form,
    }
   
    return render(request, "add_project.html", context)


from django.db.models import Q

def project_list(request):

    query = request.GET.get('q', '').strip()
    selected_project = request.GET.get('project', '').strip()
    month_filter = request.GET.get('month', '').strip()

    #  INITIALIZE queryset FIRST (critical fix)
    projects = Project.objects.select_related('department').all()

    # lightweight dropdown (already optimized)
    Projects = Project.objects.only('id', 'project_name')[:100]

    # --- Search filter ---
    if query:
        projects = projects.filter(
            Q(project_name__icontains=query) |
            Q(department__name__icontains=query) |
            Q(status__icontains=query)
        )

    # --- Project filter ---
    if selected_project:
        projects = projects.filter(id=selected_project)

    # --- Month filter ---
    if month_filter:
        try:
            year, month = map(int, month_filter.split('-'))
            projects = projects.filter(
                start_date__year=year,
                start_date__month=month
            )
        except ValueError:
            pass

    # --- Pagination ---
    paginator = Paginator(projects, 10)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    # ⚠️ IMPORTANT: avoid heavy query
    context = {
        'projects': page_obj,
        'all_projects': Projects,   # use optimized queryset, NOT .all()
        'selected_project': selected_project,
        'query': query
    }

    return render(request, 'project_list.html', context)


def delete_project(request, project_id):
    project = get_object_or_404(Project, id=project_id)
    project.delete()
    return redirect('project_list')

def edit_project(request, project_id):
    project = get_object_or_404(Project, id=project_id)
    tasks = Task.objects.filter(project=project)  # Fetch related tasks
    if request.method == "POST":
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
            return redirect('project_list')
    else:
        form = ProjectForm(instance=project)
    context = {
        'form': form,
        'tasks':tasks, 
        
        }
    return render(request, 'edit_project.html', context)
    
#-----------------------------------------#
#employee tasks 
#-----------------------------------------#
def add_task(request): 
    if request.method == 'POST':
        #  Get data from POST
        employee_id = request.POST.get('employee')
        project_id = request.POST.get('project')
        task_title = request.POST.get('task_title')
        start_date = request.POST.get('start_date')
        due_date = request.POST.get('due_date')
        priority = request.POST.get('priority')
        remarks_text = request.POST.get('remarks')
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
        mode = request.POST.get("mode")
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢

        #  Convert to proper objects
        employee_id = request.POST.get('employee') or None
        project_id = request.POST.get('project') or None
        #  Convert date strings → date objects
        from datetime import datetime

        start_date = datetime.strptime(start_date, "%Y-%m-%d").date() if start_date else None
        due_date = datetime.strptime(due_date, "%Y-%m-%d").date() if due_date else None

        today = timezone.now().date()

        #  VALIDATIONS


        #  Duplicate check
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
        duplicate = None
        if mode != "reassign":
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
            duplicate = Task.objects.filter(
                employee_id=employee_id,
                project_id=project_id,
                task_title__iexact=task_title,
                start_date=start_date,
                due_date=due_date
            ).exists()

        if duplicate:
            return JsonResponse({
                "status": "duplicate",
                "message": f"This task already assigned for {employee}."
            })

        #  Create task manually
        from django.db import DataError
        import json

        remarks = ""

        if remarks_text:
            remarks = json.dumps({
                "1": {
                    "date": str(start_date),
                    "employee_remark": "",
                    "admin_remark": remarks_text,
                    "seen": True
                }
            })
        try:
            task = Task.objects.create(
                employee_id=employee_id,
                project_id=project_id,
                task_title=task_title,
                start_date=start_date,
                due_date=due_date,
                priority=priority,
                remarks=remarks,
                employee_review="Not Started",
                is_reassigned = True if mode == "reassign" else False
            )
        except DataError:
            return redirect(f"{reverse('task_list')}?error=data_too_long")


        # Remark creation
        if task.employee:      

            # Notifications   
            tokens = DeviceToken.objects.filter(user=task.employee).values_list("token", flat=True)
            import threading

            def send_notifications(tokens, title, message):
                for token in tokens:
                    try:
                        send_push_notification(token, title, message)
                    except Exception as e:
                        print(f"Notification error: {e}")

            threading.Thread(
                target=send_notifications,
                args=(
                    list(tokens),   
                    "New Task Assigned",
                    f"You have been assigned a new task: {task.task_title}"
                )
            ).start()


        return redirect(f"{reverse('task_list')}?task_added=1")

    return JsonResponse({"status": "error", "message": "Invalid request"})


#admin
def task_list(request):
    project_id = request.GET.get('project')         
    search_query = request.GET.get('search', '')  
    editing_remark_id = request.GET.get("edit")
    month_filter = request.GET.get('month') 

    page = request.GET.get('page', 1)

    tasks = Task.objects.exclude(
    employee__role='admin'
    ).only(
        "id",
        "task_title",
        "start_date",
        "due_date",
        "employee_review",
        "remarks",
        "is_overdue",
        "employee__first_name",
        "employee__last_name"
    )
    
    if project_id:
        tasks = tasks.filter(project_id=project_id)

    if search_query:
        tasks = tasks.filter(
            Q(task_title__icontains=search_query) |
            Q(employee__first_name__icontains=search_query) |
            Q(employee__last_name__icontains=search_query)
        )

    if month_filter:
        try:
            from datetime import date

            year, month = map(int, month_filter.split('-'))

            start_date = date(year, month, 1)

            if month == 12:
                end_date = date(year + 1, 1, 1)
            else:
                end_date = date(year, month + 1, 1)

            tasks = tasks.filter(
                start_date__gte=start_date,
                start_date__lt=end_date
            )
        except ValueError:
            pass 
    
    tasks = tasks.order_by('-created_at')
    tasks = list(tasks)  
    


            
    Projects = Project.objects.only('id', 'project_name')[:100]  


    for task in tasks:
        task.pending_employee_remarks = 0
        try:
            remarks_data = json.loads(task.remarks) if task.remarks else {}
            
            #  IMPORTANT FIX
            if not isinstance(remarks_data, dict):
                remarks_data = {}

        except Exception as e:
            remarks_data = {}

        task.remark_rows = []
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
        if task.employee_review == "Completed" and not task.completed_at:
            task.completed_at = timezone.now()
            task.save(update_fields=["completed_at"])
        #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
  
        # Load saved remarks
        for key, value in remarks_data.items():

            employee_remark = value.get("employee_remark", "")
            admin_remark = value.get("admin_remark", "")

            # Count pending employee remarks
            if employee_remark and not admin_remark:
                task.pending_employee_remarks += 1

            task.remark_rows.append({
                "id": key,
                "date": value.get("date", ""),
                "employee_remark": employee_remark,
                "admin_remark": admin_remark,
                "start_date": task.start_date.strftime('%Y-%m-%d') if task.start_date else ""
            })
        # Ensure minimum 1 row
        while len(task.remark_rows) < 1:
            task.remark_rows.append({
                "date": "",
                "employee_remark": "",
                "admin_remark": "",
                "start_date": task.start_date.strftime('%Y-%m-%d') if task.start_date else ""
            })

    from django.utils.timezone import now

    today = now().date()
    
    Task.objects.filter(
        is_overdue=False,
        due_date__lt=today
    ).exclude(
        employee_review="Completed"
    ).update(is_overdue=True)   
    
    context = {
        'tasks': tasks,
        'projects': Projects,
        'employees': Employee.objects.exclude(role__in=['admin', 'tele_caller','trainee']),
        'selected_project': project_id,  
        'search_query': search_query,
        'selected_month': month_filter,     
        'editing_remark_id': int(editing_remark_id) if editing_remark_id else None,
    }

    return render(request, 'tasks.html', context)


 
def edit_task(request, task_id):
    task = get_object_or_404(Task, id=task_id)
    #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
    old_due = task.due_date
    new_due = request.POST.get("due_date")
    if str(old_due) != str(new_due):
        task.previous_due_date = old_due
        task.is_due_updated = True
    #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢

    if request.method == "POST":
        task.due_date = request.POST.get("due_date")
        task.save()

        return redirect('task_list')

    return redirect('task_list')

#✔️✔️✔️✔️✔️
def delete_task(request, task_id):
    task = get_object_or_404(Task, id=task_id)
    task.delete()
    return redirect('task_list')  


def update_review(request, pk):
    task = get_object_or_404(Task, pk=pk)
    role = getattr(request.user, 'role', None)
    #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
    if request.method == "POST":

        #  BLOCK if already completed
        if task.employee_review == "Completed":
            return redirect("list_task")

        if "employee_review" in request.POST:
            new_status = request.POST["employee_review"]

            # Optional: prevent reverting back from Completed
            if new_status == "Completed":
                task.employee_review = "Completed"
                task.completed_at = timezone.now() 
            else:
                task.employee_review = new_status

        task.save()
    #💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢💢
        

    # Redirect based on role
    if role == "employee":
        return redirect("list_task")  # Employee task list
    
    else:
        return redirect("task_list")  # Admin/manager task list
     

#employee - no changes ✔️✔️✔️
def list_task(request):
    
    user = request.user
    project_id = request.GET.get('project')
    month_filter = request.GET.get('month')

    tasks = Task.objects.filter(employee=user).order_by('-id')
    from django.db.models import Min

    first_task_date = Task.objects.filter(employee=user).aggregate(
        first_date=Min('start_date')
    )['first_date']

    if project_id:
        tasks = tasks.filter(project_id=int(project_id))

    if month_filter:
        year, month = map(int, month_filter.split('-'))

        #  BLOCK months before first task
        if first_task_date:
            if (year < first_task_date.year) or (year == first_task_date.year and month < first_task_date.month):
                tasks = tasks.none()  
            else:
                

                start_of_month = date(year, month, 1)

                if month == 12:
                    end_of_month = date(year + 1, 1, 1)
                else:
                    end_of_month = date(year, month + 1, 1)

                tasks = tasks.filter(
                    start_date__lt=end_of_month,
                    due_date__gte=start_of_month
                )
    

    #  ONLY 3 EMPTY ROWS
    import json

    for task in tasks:
        task.unread_admin_count = 0

        try:
            remarks_data = json.loads(task.remarks) if task.remarks else {}

            if not isinstance(remarks_data, dict):
                remarks_data = {}

        except Exception:
            remarks_data = {}

        task.remark_rows = []

        # Load saved data
        for key, value in remarks_data.items():

            emp_remark = value.get("employee_remark", "")
            admin_remark = value.get("admin_remark", "")

            task.remark_rows.append({
                "id": key,
                "date": value.get("date", ""),
                "employee_remark": emp_remark,
                "admin_remark": admin_remark
            })

            # Count pending admin remarks
            if admin_remark and not emp_remark:
                task.unread_admin_count += 1

        # Ensure minimum row
        while len(task.remark_rows) < 1:
            task.remark_rows.append({
                "date": "",
                "employee_remark": "",
                "admin_remark": ""
            })

    projects = Project.objects.filter(task__employee=user).distinct()
    

    return render(request, 'tasks_emp.html', {
        'tasks': tasks,
        'projects': projects,
        'selected_project': project_id,
        'selected_month': month_filter,
        'first_task_date': first_task_date,
    })



#✔️✔️✔️✔️✔️
def add_remark(request, task_id):
    if request.method == "POST":
        task = get_object_or_404(Task, id=task_id)

        dates = request.POST.getlist("date[]")
        emp_remarks = request.POST.getlist("employee_remark[]")
        admin_remarks = request.POST.getlist("admin_remark[]")

        try:
            remarks_data = json.loads(task.remarks) if task.remarks else {}

            #  CRITICAL FIX
            if not isinstance(remarks_data, dict):
                remarks_data = {}

        except Exception:
            remarks_data = {}

        row_ids = request.POST.getlist("row_id[]")

        import uuid

        for i in range(len(row_ids)):

            key = row_ids[i] if row_ids[i] else str(uuid.uuid4())

            new_emp = emp_remarks[i] if i < len(emp_remarks) else ""
            new_admin = admin_remarks[i] if i < len(admin_remarks) else ""

            existing = remarks_data.get(key, {})

            if request.user.role == "employee":

                #  LOCK employee remark after first save
                if existing.get("employee_remark"):
                    final_emp = existing.get("employee_remark")
                else:   
                    final_emp = new_emp

                final_admin = existing.get("admin_remark", "")


            elif request.user.role == "admin":

                final_emp = existing.get("employee_remark", "")

                if existing.get("admin_remark"):
                    final_admin = existing.get("admin_remark")
                else:
                    final_admin = new_admin

                    if final_admin:
                        existing["seen"] = False

            else:
                final_emp = new_emp
                final_admin = new_admin

            if not final_emp and not final_admin:
                continue

            remarks_data[key] = {
                "date": dates[i] if i < len(dates) else "",
                "employee_remark": final_emp,
                "admin_remark": final_admin,
                "seen": existing.get("seen", True)
            }




        task.remarks = json.dumps(remarks_data)
        task.save()

    if request.user.role == "employee":
        return redirect('list_task')
    else:
        return redirect('task_list')


@login_required
def mark_seen(request, task_id):
    task = get_object_or_404(Task, id=task_id)

    if request.user.role == "employee":

        remarks = json.loads(task.remarks) if task.remarks else {}

        updated = False

        for key, row in remarks.items():

            # Only mark unseen admin replies as seen
            if row.get("employee_remark") and row.get("admin_remark") and not row.get("seen", True):
                row["seen"] = True
                updated = True

        if updated:
            task.remarks = json.dumps(remarks)
            task.save()

    return JsonResponse({"status": "ok"})















from django.db.models import Count, Q

def task_report(request):
    tasks = (
        Task.objects
        .select_related('project', 'employee')
        .order_by('-start_date')
    )
    projects = Project.objects.all()
    employees = Employee.objects.all()

    # --- Employee filter ---
    employee_id = request.GET.get("employee")

    if employee_id and employee_id != "all":
        tasks = tasks.filter(employee_id=employee_id)

    # ---- Project based card stats (FIXED SAFE VERSION) ----
    project_stats = (
        tasks
        .values('project_id')
        .annotate(
            total=Count('id'),
            completed=Count('id', filter=Q(employee_review="Completed"))
        )
    )

    project_stats_map = {
        p['project_id']: p
        for p in project_stats
    }

    project_cards = []

    for project in projects:
        stats = project_stats_map.get(project.id)

        total_p = stats['total'] if stats else 0
        completed_p = stats['completed'] if stats else 0

        percent = int((completed_p / total_p) * 100) if total_p else 0

        project_cards.append({
            "name": project.project_name,
            "total": total_p,
            "completed": completed_p,
            "percent": percent,
        })

    # ---- Counts ----
    counts = tasks.aggregate(
        total_tasks=Count('id'),
        pending=Count('id', filter=Q(employee_review="Inprogress")),
        completed=Count('id', filter=Q(employee_review="Completed")),
    )

    total = counts['total_tasks'] or 0

    if total > 0:
        completed_percent = round((counts['completed'] / total) * 100, 1)
        pending_percent = round((counts['pending'] / total) * 100, 1)
    else:
        completed_percent = running_percent = pending_percent = 0

    project_names = [p['name'] for p in project_cards]
    project_percents = [p['percent'] for p in project_cards]

    overall_completed = sum(p['completed'] for p in project_cards)
    overall_total = sum(p['total'] for p in project_cards)

    # ---- Employee workload (SAFE OPTIMIZED) ----
    employee_stats = (
        tasks
        .values('employee_id')
        .annotate(
            total=Count('id'),
            completed=Count('id', filter=Q(employee_review="Completed"))
        )
    )

    employee_stats_map = {
        e['employee_id']: e
        for e in employee_stats
    }

    max_dots = 10
    employee_workload = []

    for emp in employees:
        stats = employee_stats_map.get(emp.id)

        total_e = stats['total'] if stats else 0
        completed_e = stats['completed'] if stats else 0

        remaining = total_e - completed_e

        assigned_dots = min(remaining, max_dots)
        empty_dots = max_dots - assigned_dots

        employee_workload.append({
            "name": emp.get_full_name(),
            "role": getattr(emp, "designation", "Employee"),
            "assigned_dots": assigned_dots,
            "empty_dots": empty_dots,
            "total": total_e,
            "completed": completed_e,
        })

    context = {
        "total_tasks": total,
        "pending": counts["pending"],
        "completed": counts["completed"],

        "project_cards": project_cards,

        "completed_percent": completed_percent,
        "pending_percent": pending_percent,

        "tasks": tasks,
        "projects": projects,
        "employees": employees,
        "selected_employee": employee_id,

        "project_names": project_names,
        "project_percents": project_percents,
        "overall_completed": overall_completed,
        "overall_total": overall_total,

        "employee_workload": employee_workload,
    }

    return render(request, "taskreport.html", context)