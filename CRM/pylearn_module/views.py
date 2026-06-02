from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.http import HttpResponse, JsonResponse
from django.template import TemplateSyntaxError
from django.template.loader import select_template
from django.db import transaction

from .models import Lesson, UserProgress


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_sidebar_context(user, all_lessons, current_lesson):
    """
    Return a list of dicts enriched with unlock / completion state
    for the sidebar navigation.

    Unlock logic:
      - Lesson with order=0 is always unlocked.
      - Any subsequent lesson is unlocked only when ALL lessons with a
        lower order value have been completed by this user.
    """
    completed_ids = UserProgress.get_completed_lesson_ids(user)

    sidebar_lessons = []
    for lesson in all_lessons:
        if lesson.order == 0:
            is_locked = False
        else:
            prerequisite_lessons = [l for l in all_lessons if l.order < lesson.order]
            is_locked = not all(l.pk in completed_ids for l in prerequisite_lessons)

        sidebar_lessons.append(
            {
                "lesson": lesson,
                "is_completed": lesson.pk in completed_ids,
                "is_current": lesson.pk == current_lesson.pk,
                "is_locked": is_locked,
            }
        )

    return sidebar_lessons


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

@login_required
def first_lesson_redirect(request):
    first_lesson = Lesson.objects.filter(is_published=True).order_by("order").first()
    if not first_lesson:
        return HttpResponse("No lessons available")

    return redirect("pylearn:lesson", slug=first_lesson.slug)


@login_required
def lesson_view(request, slug):
    """
    Main lesson page.

    GET  → render the lesson template with sidebar + progress context.
    POST → mark the current lesson as completed and redirect to next.
    """
    slug = slug.lower()
    lesson = get_object_or_404(Lesson, slug=slug, is_published=True)
    all_lessons = list(Lesson.objects.filter(is_published=True).order_by("order"))

    # Resolve the Employee record linked to request.user.
    # Adjust the attribute lookup to match your project's auth setup.
    employee = getattr(request.user, "employee", None) or request.user

    # ----- Unlock gate -----
    if lesson.order > 0:
        prerequisite_lessons = [l for l in all_lessons if l.order < lesson.order]
        completed_ids = UserProgress.get_completed_lesson_ids(employee)
        all_prerequisites_done = all(l.pk in completed_ids for l in prerequisite_lessons)

        if not all_prerequisites_done:
            # Redirect to the first incomplete prerequisite
            for prereq in sorted(prerequisite_lessons, key=lambda l: l.order):
                if prereq.pk not in completed_ids:
                    return redirect("pylearn:lesson", slug=prereq.slug)

    # ----- Progress record -----
    progress, _ = UserProgress.objects.get_or_create(
        user=employee,
        lesson=lesson,
    )

    # ----- POST: mark complete -----
    if request.method == "POST":
        if not progress.completed:
            progress.completed = True
            progress.completed_at = timezone.now()
            progress.save(update_fields=["completed", "completed_at"])

        next_lesson = lesson.get_next()
        if next_lesson:
            return redirect("pylearn:lesson", slug=next_lesson.slug)
        return redirect("pylearn:lesson", slug=lesson.slug)

    # ----- Build context -----
    sidebar_lessons = _build_sidebar_context(employee, all_lessons, lesson)
    completed_ids = UserProgress.get_completed_lesson_ids(employee)
    total_completed = len(completed_ids)
    total_lessons = len(all_lessons)
    progress_pct = int((total_completed / total_lessons) * 100) if total_lessons else 0

    fallback_lesson_template = "pylearn/lessons/default.html"
    try:
        lesson_content_template = select_template(
            [
                f"pylearn/lessons/{lesson.slug}.html",
                fallback_lesson_template,
            ]
        )
    except TemplateSyntaxError:
        lesson_content_template = select_template([fallback_lesson_template])

    context = {
        "lesson": lesson,
        "progress": progress,
        "sidebar_lessons": sidebar_lessons,
        "prev_lesson": lesson.get_previous(),
        "next_lesson": lesson.get_next(),
        "total_completed": total_completed,
        "total_lessons": total_lessons,
        "progress_pct": progress_pct,
        # Resolved by Django's template loader with a safe fallback.
        "lesson_template": lesson_content_template.origin.template_name,
    }

    return render(request, "lesson_base_pylearn.html", context)


@login_required
@transaction.atomic
def mark_complete_api(request, slug):
    """
    Lightweight JSON endpoint to mark a lesson complete via fetch().
    POST /learn/python/<slug>/complete/
    """
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    slug = slug.lower()
    lesson = get_object_or_404(Lesson, slug=slug, is_published=True)
    employee = getattr(request.user, "employee", None) or request.user

    completed_ids = set(
        UserProgress.objects.filter(
            user=employee,
            completed=True,
            lesson__is_published=True,
        ).values_list("lesson_id", flat=True)
    )
    has_locked_prerequisite = (
        Lesson.objects.filter(is_published=True, order__lt=lesson.order)
        .exclude(pk__in=completed_ids)
        .exists()
    )
    if has_locked_prerequisite:
        return JsonResponse(
            {"success": False, "error": "Lesson is locked"},
            status=403,
        )

    # Use select_for_update to prevent race conditions
    progress = UserProgress.objects.select_for_update().filter(user=employee, lesson=lesson).first()
    if not progress:
        progress = UserProgress.objects.create(
            user=employee, 
            lesson=lesson, 
            completed=True, 
            completed_at=timezone.now()
        )
        completed_ids.add(lesson.pk)
    elif not progress.completed:
        progress.completed = True
        progress.completed_at = timezone.now()
        progress.save(update_fields=["completed", "completed_at"])
        completed_ids.add(lesson.pk)

    total_lessons = Lesson.objects.filter(is_published=True).count()
    completed_count = UserProgress.objects.filter(
        user=employee,
        completed=True,
        lesson__is_published=True
    ).count()

    progress_percent = (
        int((completed_count / total_lessons) * 100) if total_lessons else 0
    )
    next_lesson = Lesson.objects.filter(
        is_published=True,
        order=lesson.order + 1,
    ).first()

    return JsonResponse(
        {
            "success": True,
            "completed_slug": lesson.slug,
            "next_slug": next_lesson.slug if next_lesson else None,
            "progress_percent": progress_percent,
            "completed_ids": list(completed_ids),
        }
    )
