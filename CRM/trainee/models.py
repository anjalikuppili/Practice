from django.db import models
from django.conf import settings


class Material(models.Model):
    COURSE_CHOICES = [
        ('python', 'Python'),
        ('java', 'Java'),
        ('react', 'React'),
        ('android', 'Android'),
        ('cyber', 'Cyber Security'),
    ]

    title = models.CharField(max_length=255)
    file = models.FileField(upload_to='materials/')
    course_type = models.CharField(max_length=50, choices=COURSE_CHOICES)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='uploaded_materials'
    )

    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='trainer_materials'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title