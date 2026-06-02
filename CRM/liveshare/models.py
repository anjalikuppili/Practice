from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.utils.crypto import get_random_string



class Workbook(models.Model):
    name = models.CharField(max_length=255)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="liveshare_workbooks",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("owner", "name")
        indexes = [
            models.Index(fields=["owner", "name"]),
        ]

    def __str__(self):
        return self.name


class Sheet(models.Model):
    name = models.CharField(max_length=255)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="liveshare_sheets",
    )
    workbook = models.ForeignKey(
        Workbook,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sheets",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    row_count = models.PositiveIntegerField(default=1)
    col_count = models.PositiveIntegerField(default=5)

    def __str__(self):
        return self.name
    
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "name"], name="unique_sheet_name_per_owner")
        ]



class SheetHeader(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, related_name="headers")
    col_index = models.PositiveIntegerField()
    name = models.CharField(max_length=255)

    class Meta:
        ordering = ["col_index"]
        unique_together = ("sheet", "col_index")
        indexes = [
            models.Index(fields=["sheet", "col_index"]),
        ]


class SheetColumnMeta(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, related_name="column_meta")
    col_index = models.PositiveIntegerField()

    field_type = models.CharField(
        max_length=20,
        choices=[
            ("text", "Text"),
            ("number", "Number"),
            ("status", "Status"),
        ],
        default="text"
    )

    options = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["col_index"]
        unique_together = ("sheet", "col_index")
        indexes = [
            models.Index(fields=["sheet", "col_index"]),
        ]


class SheetData(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, related_name="cells")
    row_index = models.PositiveIntegerField()
    col_index = models.PositiveIntegerField()

    value = models.TextField(blank=True)
    style = models.JSONField(default=dict, blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["row_index", "col_index"]
        unique_together = ("sheet", "row_index", "col_index")
        indexes = [
            models.Index(fields=["sheet", "row_index"]),
            models.Index(fields=["sheet", "col_index"]),
            models.Index(fields=["sheet", "row_index", "col_index"]),  # 🔥 fast cell fetch
        ]


class ImportJob(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE, null=True, blank=True)
    workbook = models.ForeignKey(
        Workbook,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="import_jobs",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="liveshare_import_jobs",
    )
    filename = models.CharField(max_length=255)

    status = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending"),
            ("running", "Running"),
            ("done", "Done"),
            ("failed", "Failed"),
        ],
        default="pending"
    )

    progress = models.PositiveIntegerField(default=0)
    total_rows = models.PositiveIntegerField(default=0)

    error_message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CellHistory(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE)
    row_index = models.PositiveIntegerField()
    col_index = models.PositiveIntegerField()

    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)

    edited_by = models.ForeignKey(
        "add_employee.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    edited_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["sheet", "row_index", "col_index"]),
        ]


class BugComment(models.Model):
    sheet = models.ForeignKey(Sheet, on_delete=models.CASCADE)
    row_index = models.PositiveIntegerField()

    user = models.ForeignKey(
        "add_employee.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["sheet", "row_index"]),
        ]


class ShareLink(models.Model):
    token = models.CharField(max_length=64, unique=True, db_index=True)
    password_hash = models.CharField(max_length=255, blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_liveshare_links",
    )
    can_edit = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    workbook = models.ForeignKey(
        Workbook,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="share_links",
    )
    sheets = models.ManyToManyField(Sheet, blank=True, related_name="share_links")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["created_by", "is_active"]),
            models.Index(fields=["workbook", "is_active"]),
        ]

    @property
    def has_password(self):
        return bool(self.password_hash)

    def set_password(self, raw_password):
        self.password_hash = make_password(raw_password) if raw_password else ""

    def check_password(self, raw_password):
        if not self.password_hash:
            return True
        return check_password(raw_password or "", self.password_hash)

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = get_random_string(48)
        super().save(*args, **kwargs)
