import json
from typing import Any, Callable

from django.db import models, transaction

from .models import Sheet, SheetColumnMeta, SheetData, SheetHeader

VALID_FIELD_TYPES = {"text", "number", "status"}
DEFAULT_STATUS_OPTIONS = ["Open", "In Progress", "Fixed", "Closed", "Reopened"]


def sanitize_options(raw_options: Any) -> list:
    """Convert raw options to list - purely parsing, no validation"""
    if isinstance(raw_options, list):
        return raw_options

    if isinstance(raw_options, str):
        try:
            parsed = json.loads(raw_options)
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
        return parsed if isinstance(parsed, list) else []

    return []


# FIX: Remove this function entirely - it corrupts options
# def sanitize_sheet_meta_options(sheet: Sheet) -> list[SheetColumnMeta]:
#     metas = list(SheetColumnMeta.objects.filter(sheet=sheet).order_by("col_index", "id"))
#     dirty = []
#
#     for meta in metas:
#         clean_options = sanitize_options(meta.options)
#         if meta.options != clean_options:
#             meta.options = clean_options
#             dirty.append(meta)
#
#     if dirty:
#         SheetColumnMeta.objects.bulk_update(dirty, ["options"])
#
#     return metas


def _schedule_on_commit(on_commit: Callable[[dict], None] | None, payload: dict) -> None:
    if on_commit is None:
        return

    transaction.on_commit(lambda: on_commit(dict(payload)))


def _dedupe_sheet_columns(sheet: Sheet) -> None:
    for model_cls in (SheetHeader, SheetColumnMeta):
        duplicates = (
            model_cls.objects.filter(sheet=sheet)
            .values("col_index")
            .annotate(dup_count=models.Count("id"), keep_id=models.Max("id"))
            .filter(dup_count__gt=1)
        )
        for item in duplicates:
            model_cls.objects.filter(sheet=sheet, col_index=item["col_index"]).exclude(id=item["keep_id"]).delete()

    cell_duplicates = (
        SheetData.objects.filter(sheet=sheet)
        .values("row_index", "col_index")
        .annotate(dup_count=models.Count("id"), keep_id=models.Max("id"))
        .filter(dup_count__gt=1)
    )
    for item in cell_duplicates:
        SheetData.objects.filter(
            sheet=sheet,
            row_index=item["row_index"],
            col_index=item["col_index"],
        ).exclude(id=item["keep_id"]).delete()


def _normalize_sheet_columns(sheet: Sheet) -> None:
    _dedupe_sheet_columns(sheet)

    SheetHeader.objects.filter(sheet=sheet, col_index__gte=sheet.col_count).delete()
    SheetColumnMeta.objects.filter(sheet=sheet, col_index__gte=sheet.col_count).delete()
    SheetData.objects.filter(sheet=sheet, col_index__gte=sheet.col_count).delete()

    existing_headers = set(
        SheetHeader.objects.filter(sheet=sheet).values_list("col_index", flat=True)
    )
    existing_metas = set(
        SheetColumnMeta.objects.filter(sheet=sheet).values_list("col_index", flat=True)
    )

    missing_headers = []
    missing_metas = []
    for col_index in range(sheet.col_count):
        if col_index not in existing_headers:
            missing_headers.append(
                SheetHeader(sheet=sheet, col_index=col_index, name=f"Column {col_index + 1}")
            )
        if col_index not in existing_metas:
            missing_metas.append(
                SheetColumnMeta(
                    sheet=sheet,
                    col_index=col_index,
                    field_type="text",
                    options=[],
                )
            )

    if missing_headers:
        SheetHeader.objects.bulk_create(missing_headers)
    if missing_metas:
        SheetColumnMeta.objects.bulk_create(missing_metas)


def _assert_column_integrity(sheet: Sheet) -> None:
    header_indexes = list(
        SheetHeader.objects.filter(sheet=sheet).values_list("col_index", flat=True)
    )
    meta_indexes = list(
        SheetColumnMeta.objects.filter(sheet=sheet).values_list("col_index", flat=True)
    )
    expected = list(range(sheet.col_count))

    assert len(header_indexes) == len(set(header_indexes))
    assert len(meta_indexes) == len(set(meta_indexes))
    assert sorted(header_indexes) == expected
    assert sorted(meta_indexes) == expected

    has_duplicate_cells = (
        SheetData.objects.filter(sheet=sheet)
        .values("row_index", "col_index")
        .annotate(dup_count=models.Count("id"))
        .filter(dup_count__gt=1)
        .exists()
    )
    assert not has_duplicate_cells
    assert not SheetData.objects.filter(sheet=sheet, col_index__gte=sheet.col_count).exists()


def insert_column_atomic(
    sheet_id: int,
    requested_index: int | None,
    field_type: str,
    options: Any,
    on_commit: Callable[[dict], None] | None = None,
) -> dict:
    if field_type not in VALID_FIELD_TYPES:
        return {"ok": False, "error": "Invalid field type"}

    clean_options = sanitize_options(options)

    try:
        with transaction.atomic():
            sheet = Sheet.objects.select_for_update().get(id=sheet_id)
            _normalize_sheet_columns(sheet)

            if requested_index is None:
                insert_at = sheet.col_count
            else:
                insert_at = max(0, min(int(requested_index), sheet.col_count))

            temp_offset = sheet.col_count + 1000
            for model_cls in (SheetHeader, SheetColumnMeta, SheetData):
                model_cls.objects.filter(sheet=sheet, col_index__gte=insert_at).update(
                    col_index=models.F("col_index") + temp_offset
                )
            for model_cls in (SheetHeader, SheetColumnMeta, SheetData):
                model_cls.objects.filter(sheet=sheet, col_index__gte=temp_offset).update(
                    col_index=models.F("col_index") - temp_offset + 1
                )

            SheetHeader.objects.create(
                sheet=sheet,
                col_index=insert_at,
                name=f"Column {insert_at + 1}",
            )
            SheetColumnMeta.objects.create(
                sheet=sheet,
                col_index=insert_at,
                field_type=field_type,
                options=clean_options,
            )

            if sheet.row_count > 0:
                SheetData.objects.bulk_create(
                    [
                        SheetData(sheet=sheet, row_index=row_index, col_index=insert_at, value="")
                        for row_index in range(sheet.row_count)
                    ],
                    batch_size=1000,
                )

            sheet.col_count += 1
            sheet.save(update_fields=["col_count"])

            _assert_column_integrity(sheet)

            result = {
                "ok": True,
                "sheet_id": sheet.id,
                "col_index": insert_at,
                "col_count": sheet.col_count,
                "field_type": field_type,
            }
            _schedule_on_commit(on_commit, result)
            return result
    except AssertionError:
        return {"ok": False, "error": "Column integrity check failed"}


def delete_column_atomic(
    sheet_id: int,
    col_index: int,
    on_commit: Callable[[dict], None] | None = None,
) -> dict:
    try:
        with transaction.atomic():
            sheet = Sheet.objects.select_for_update().get(id=sheet_id)
            _normalize_sheet_columns(sheet)

            if col_index < 0 or col_index >= sheet.col_count:
                return {"ok": False, "error": "Invalid column index"}
            if sheet.col_count <= 1:
                return {"ok": False, "error": "Cannot delete last column"}

            for model_cls in (SheetHeader, SheetData, SheetColumnMeta):
                model_cls.objects.filter(sheet=sheet, col_index=col_index).delete()
            for model_cls in (SheetHeader, SheetData, SheetColumnMeta):
                model_cls.objects.filter(sheet=sheet, col_index__gt=col_index).update(
                    col_index=models.F("col_index") - 1
                )

            sheet.col_count -= 1
            sheet.save(update_fields=["col_count"])

            _normalize_sheet_columns(sheet)
            _assert_column_integrity(sheet)

            result = {
                "ok": True,
                "sheet_id": sheet.id,
                "col_index": col_index,
                "col_count": sheet.col_count,
            }
            _schedule_on_commit(on_commit, result)
            return result
    except AssertionError:
        return {"ok": False, "error": "Column integrity check failed"}


def reorder_column_atomic(
    sheet_id: int,
    from_col: int,
    to_col: int,
    on_commit: Callable[[dict], None] | None = None,
) -> dict:
    try:
        with transaction.atomic():
            sheet = Sheet.objects.select_for_update().get(id=sheet_id)
            _normalize_sheet_columns(sheet)

            total_cols = sheet.col_count
            if from_col == to_col:
                return {
                    "ok": True,
                    "status": "same",
                    "sheet_id": sheet.id,
                    "from": from_col,
                    "to": to_col,
                    "col_count": sheet.col_count,
                }
            if from_col < 0 or to_col < 0 or from_col >= total_cols or to_col >= total_cols:
                return {"ok": False, "error": "Invalid column index"}

            headers = list(
                SheetHeader.objects.select_for_update().filter(sheet=sheet).order_by("col_index", "id")
            )
            metas = list(
                SheetColumnMeta.objects.select_for_update().filter(sheet=sheet).order_by("col_index", "id")
            )

            temp_offset = total_cols + 1000

            for header in headers:
                header.col_index += temp_offset
            SheetHeader.objects.bulk_update(headers, ["col_index"])

            for meta in metas:
                meta.col_index += temp_offset
            SheetColumnMeta.objects.bulk_update(metas, ["col_index"])

            reordered_headers = list(headers)
            moved_header = reordered_headers.pop(from_col)
            reordered_headers.insert(to_col, moved_header)
            for new_index, header in enumerate(reordered_headers):
                header.col_index = new_index
            SheetHeader.objects.bulk_update(reordered_headers, ["col_index"])

            reordered_metas = list(metas)
            moved_meta = reordered_metas.pop(from_col)
            reordered_metas.insert(to_col, moved_meta)
            for new_index, meta in enumerate(reordered_metas):
                meta.col_index = new_index
            SheetColumnMeta.objects.bulk_update(reordered_metas, ["col_index"])

            order = list(range(total_cols))
            moved_col = order.pop(from_col)
            order.insert(to_col, moved_col)
            moved_mapping = {
                old_col: new_col
                for new_col, old_col in enumerate(order)
                if old_col != new_col
            }

            if moved_mapping:
                SheetData.objects.filter(sheet=sheet, col_index__in=moved_mapping.keys()).update(
                    col_index=models.F("col_index") + temp_offset
                )
                for old_col, new_col in moved_mapping.items():
                    SheetData.objects.filter(sheet=sheet, col_index=old_col + temp_offset).update(
                        col_index=new_col
                    )

            _assert_column_integrity(sheet)

            result = {
                "ok": True,
                "status": "ok",
                "sheet_id": sheet.id,
                "from": from_col,
                "to": to_col,
                "col_count": sheet.col_count,
            }
            _schedule_on_commit(on_commit, result)
            return result
    except AssertionError:
        return {"ok": False, "error": "Column integrity check failed"}