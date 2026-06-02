from datetime import date
from calendar import monthrange
from django.shortcuts import render, redirect
from add_employee.models import Employee
from etimeoffice.context_processors import inout_punch_context
from tasks.models import TraineeTask
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.contrib import messages
from .models import Material





@login_required
def trainee_dashboard(request):
    if not request.user.is_authenticated:
        return redirect('login')

    user = request.user
    manager = user.employee_manager
    shift = user.assigned_shift

    today = date.today()

    experience_years = None
    if user.join_date:
        experience_years = today.year - user.join_date.year

    # ---------- ATTENDANCE ----------
    from_date = today.replace(day=1)
    to_date = today

    api_context = inout_punch_context(
        request,
        emp_code=user.employee_code,
        from_date=from_date,
        to_date=to_date
    )

    attendance = api_context.get("attendance", {})
    total = attendance.get("total_working", 0)
    present = attendance.get("present_days", 0)
    half = attendance.get("half_days", 0)

    percent = 0
    if total > 0:
        percent = round(((present + (half * 0.5)) / total) * 100)

    # ---------- LIVE STATUS (FIXED) ----------
    today_str = today.strftime("%d/%m/%Y")

    records = api_context.get("InOutPunchData", [])

    today_records = [
        r for r in records
        if (r.get("DateString") or "").replace("-", "/") == today_str
    ]

    latest = today_records[-1] if today_records else None

    live_status = {
        "in_time": latest.get("INTime") if latest else None,
        "out_time": latest.get("OUTTime") if latest else None,
        "work_time": latest.get("WorkTime") if latest else None,
        "break_time": latest.get("BreakTime") if latest else None,
        "status": latest.get("Status") if latest else None,
        "late_in": latest.get("Late_In") if latest else None,
    }

    # ---------- TASK PERFORMANCE ----------
    tasks = TraineeTask.objects.filter(trainee=user)

    total_tasks = tasks.count()
    task_not_started = tasks.filter(trainee_review="Not Started").count()
    task_inprogress = tasks.filter(trainee_review="Inprogress").count()
    task_completed = tasks.filter(trainee_review="Completed").count()

    # ---------- FINAL CONTEXT ----------
    context = {
        "attendance_percent": percent,
        "attendance": attendance,
        "employee": user,

        "task_total": total_tasks,
        "task_not_started": task_not_started,
        "task_inprogress": task_inprogress,
        "task_completed": task_completed,

        "manager": manager,
        "shift": shift,
        "experience_years": experience_years,
        "live_status": live_status,
    }

    return render(request, "trainee_dashboard.html", context)





@login_required
def materials_list(request):
    user = request.user
    materials = Material.objects.none()
    trainer = None  # ✅ important

    # TRAINER (employee role)
    if user.role == 'employee':
        materials = Material.objects.filter(trainer=user)

    # TRAINEE
    elif user.role == 'trainee':
        if user.assigned_to_id:
            # ✅ reliable FK fetch
            trainer = Employee.objects.filter(id=user.assigned_to_id).first()

            if trainer:
                materials = Material.objects.filter(trainer=trainer)
        else:
            materials = Material.objects.none()

    context = {
        'materials': materials.order_by('-created_at'),
        'trainer': trainer  # ✅ required for UI
    }

    return render(request, 'materials.html', context)
@login_required
def upload_material(request):
    user = request.user

    # 🔐 Restrict access
    if user.role != 'employee':
        messages.error(request, "Unauthorized access")
        return redirect('materials_list')

    if request.method == 'POST':
        title = request.POST.get('title')
        course_type = request.POST.get('course_type')
        file = request.FILES.get('file')

        # Basic validation
        if not title or not file:
            messages.error(request, "Title and file are required")
            return redirect('upload_material')

        # Optional: file size limit (5MB)
        if file.size > 5 * 1024 * 1024:
            messages.error(request, "File too large (max 5MB)")
            return redirect('upload_material')

        Material.objects.create(
            title=title,
            file=file,
            course_type=course_type,
            uploaded_by=user,
            trainer=user
        )

        messages.success(request, "Material uploaded successfully")
        return redirect('materials_list')

    return render(request, 'upload_material.html')