import csv
import os
import uuid

import openpyxl
from celery import shared_task
from django.contrib.auth import get_user_model

from .models import ImportJob, Sheet, SheetColumnMeta, SheetData, SheetHeader, Workbook


def get_unique_sheet_name(base_name, owner):
    name = base_name
    i = 1
    while Sheet.objects.filter(owner=owner, name=name).exists():
        name = f"{base_name} ({i})"
        i += 1
    return name


def get_unique_workbook_name(base_name, owner):
    name = base_name
    i = 1
    while Workbook.objects.filter(owner=owner, name=name).exists():
        name = f"{base_name} ({i})"
        i += 1
    return name


def _get_owner_for_job(job):
    if job.created_by_id:
        return job.created_by
    if job.workbook_id and job.workbook and job.workbook.owner_id:
        return job.workbook.owner

    user_model = get_user_model()
    owner = user_model.objects.order_by("id").first()
    if owner:
        return owner

    fallback_email = f"liveshare-owner-{uuid.uuid4().hex[:8]}@local"
    return user_model.objects.create(
        email=fallback_email,
        first_name="System",
        last_name="Owner",
        is_active=False,
    )


def _ensure_workbook(job):
    if job.workbook_id:
        return job.workbook

    owner = _get_owner_for_job(job)
    base_name = os.path.splitext(job.filename)[0] or "Imported Workbook"
    workbook = Workbook.objects.create(
        name=get_unique_workbook_name(base_name, owner),
        owner=owner,
    )
    job.workbook = workbook
    job.save(update_fields=["workbook"])
    return workbook


@shared_task
def import_csv_task(job_id, file_path):
    job = ImportJob.objects.select_related("created_by", "workbook__owner").get(id=job_id)

    try:
        job.status = "running"
        job.progress = 0
        job.error_message = ""
        job.save(update_fields=["status", "progress", "error_message"])

        owner = _get_owner_for_job(job)
        workbook = _ensure_workbook(job)

        base_name = os.path.splitext(job.filename)[0]
        sheet_name = get_unique_sheet_name(base_name, owner)

        sheet = Sheet.objects.create(
            name=sheet_name,
            row_count=0,
            col_count=0,
            owner=owner,
            workbook=workbook,
        )
        job.sheet = sheet
        job.save(update_fields=["sheet"])

        with open(file_path, "r", encoding="utf-8", errors="ignore") as csv_file:
            total_lines = sum(1 for _ in csv_file)

        total_rows = total_lines - 1
        if total_rows <= 0:
            job.status = "failed"
            job.error_message = "CSV file has no data rows"
            job.save(update_fields=["status", "error_message"])
            return

        job.total_rows = total_rows
        job.save(update_fields=["total_rows"])

        with open(file_path, "r", encoding="utf-8", errors="ignore") as csv_file:
            reader = csv.reader(csv_file)

            headers = next(reader, None)
            if not headers:
                job.status = "failed"
                job.error_message = "CSV has no headers"
                job.save(update_fields=["status", "error_message"])
                return

            sheet.col_count = len(headers)
            sheet.save(update_fields=["col_count"])

            for c, name in enumerate(headers):
                safe_name = str(name).strip()[:255]

                SheetHeader.objects.update_or_create(
                    sheet=sheet,
                    col_index=c,
                    defaults={"name": safe_name},
                )

                SheetColumnMeta.objects.update_or_create(
                    sheet=sheet,
                    col_index=c,
                    defaults={"field_type": "text", "options": []},
                )

            bulk = []
            row_count = 0

            for r, row in enumerate(reader):
                row_count += 1

                for c, val in enumerate(row):
                    bulk.append(
                        SheetData(
                            sheet=sheet,
                            row_index=r,
                            col_index=c,
                            value=str(val),
                        )
                    )

                if len(bulk) >= 5000:
                    SheetData.objects.bulk_create(bulk, batch_size=1000)
                    bulk.clear()

                if r % 100 == 0:
                    percent = int((r / total_rows) * 100)
                    job.progress = min(percent, 99)
                    job.save(update_fields=["progress"])

            if bulk:
                SheetData.objects.bulk_create(bulk, batch_size=1000)

            sheet.row_count = row_count
            sheet.save(update_fields=["row_count"])

        job.status = "done"
        job.progress = 100
        job.save(update_fields=["status", "progress"])

    except Exception as exc:
        job.status = "failed"
        job.error_message = str(exc)
        job.save(update_fields=["status", "error_message"])


@shared_task
def import_xlsx_task(job_id, file_path):
    job = ImportJob.objects.select_related("created_by", "workbook__owner").get(id=job_id)

    try:
        job.status = "running"
        job.progress = 0
        job.error_message = ""
        job.save(update_fields=["status", "progress", "error_message"])

        owner = _get_owner_for_job(job)
        workbook = _ensure_workbook(job)

        wb = openpyxl.load_workbook(file_path, data_only=True)
        sheetnames = wb.sheetnames
        total_tabs = len(sheetnames)

        if total_tabs == 0:
            job.status = "failed"
            job.error_message = "Excel file has no sheets"
            job.save(update_fields=["status", "error_message"])
            return

        created_first_sheet = None
        base_file = os.path.splitext(job.filename)[0]

        for tab_index, tab_name in enumerate(sheetnames):
            ws = wb[tab_name]
            total_rows = ws.max_row
            total_cols = ws.max_column

            if total_rows < 1 or total_cols < 1:
                continue

            sheet_name = get_unique_sheet_name(f"{base_file} - {tab_name}", owner)
            sheet = Sheet.objects.create(
                name=sheet_name,
                row_count=0,
                col_count=0,
                owner=owner,
                workbook=workbook,
            )

            if created_first_sheet is None:
                created_first_sheet = sheet
                job.sheet = sheet
                job.save(update_fields=["sheet"])

            headers = []
            for c in range(1, total_cols + 1):
                val = ws.cell(row=1, column=c).value
                headers.append(str(val).strip() if val else f"Column {c}")

            sheet.col_count = total_cols
            sheet.row_count = total_rows - 1
            sheet.save(update_fields=["col_count", "row_count"])

            for c, name in enumerate(headers):
                SheetHeader.objects.update_or_create(
                    sheet=sheet,
                    col_index=c,
                    defaults={"name": name[:255]},
                )

                SheetColumnMeta.objects.update_or_create(
                    sheet=sheet,
                    col_index=c,
                    defaults={"field_type": "text", "options": []},
                )

            bulk = []
            inserted_rows = 0

            for r in range(2, total_rows + 1):
                inserted_rows += 1

                for c in range(1, total_cols + 1):
                    val = ws.cell(row=r, column=c).value
                    bulk.append(
                        SheetData(
                            sheet=sheet,
                            row_index=inserted_rows - 1,
                            col_index=c - 1,
                            value="" if val is None else str(val),
                        )
                    )

                if len(bulk) >= 5000:
                    SheetData.objects.bulk_create(bulk, batch_size=1000)
                    bulk.clear()

            if bulk:
                SheetData.objects.bulk_create(bulk, batch_size=1000)

            job.progress = int(((tab_index + 1) / total_tabs) * 100)
            job.save(update_fields=["progress"])

        job.status = "done"
        job.progress = 100
        job.save(update_fields=["status", "progress"])

    except Exception as exc:
        job.status = "failed"
        job.error_message = str(exc)
        job.save(update_fields=["status", "error_message"])
