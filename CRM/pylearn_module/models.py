from django.db import models
from django.utils.text import slugify
from django.conf import settings


class Lesson(models.Model):
    """
    Represents a single Python lesson in the pylearn module.
    Ordered sequentially; unlock logic is based on `order`.
    """

    slug = models.SlugField(
        max_length=120,
        unique=True,
        db_index=True,
        help_text="URL-safe identifier, e.g. 'intro-to-python'",
    )
    title = models.CharField(max_length=200)
    order = models.PositiveIntegerField(
        default=0,
        db_index=True,
        help_text="Ascending order determines unlock sequence (0 = first).",
    )
    description = models.TextField(blank=True)
    estimated_minutes = models.PositiveSmallIntegerField(default=5)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "pylearn_module"
        ordering = ["order"]
        verbose_name = "PyLearn Lesson"
        verbose_name_plural = "PyLearn Lessons"

    def __str__(self):
        return f"[{self.order}] {self.title}"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        if self.slug:
            self.slug = self.slug.lower()
        super().save(*args, **kwargs)

    def get_previous(self):
        """Return the lesson with the immediately lower order, or None."""
        return (
            Lesson.objects.filter(order__lt=self.order, is_published=True)
            .order_by("-order")
            .first()
        )

    def get_next(self):
        """Return the lesson with the immediately higher order, or None."""
        return (
            Lesson.objects.filter(order__gt=self.order, is_published=True)
            .order_by("order")
            .first()
        )


class UserProgress(models.Model):
    """
    Tracks per-user completion state for each lesson.
    Linked to the project's Employee model via a string reference
    to avoid hard coupling.
    """

    # Change 'employees.Employee' to the actual app_label.ModelName in your project.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,   # ✅ correct way
        on_delete=models.CASCADE,
        related_name="pylearn_progress",
    )
    lesson = models.ForeignKey(
        Lesson,
        on_delete=models.CASCADE,
        related_name="user_progress",
    )
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "pylearn_module"
        unique_together = ("user", "lesson")
        verbose_name = "PyLearn User Progress"
        verbose_name_plural = "PyLearn User Progress Entries"

    def __str__(self):
        status = "✓" if self.completed else "○"
        return f"{status} {self.user} — {self.lesson.title}"

    @classmethod
    def get_completed_lesson_ids(cls, user):
        """Return a set of lesson PKs the user has completed."""
        return set(
            cls.objects.filter(user=user, completed=True).values_list(
                "lesson_id", flat=True
            )
        )
