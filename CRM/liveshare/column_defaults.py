from django.db import transaction

from .models import Sheet, SheetColumnMeta, SheetHeader

DEFAULT_COLUMNS = [
    {"name": "Bug ID"},
    {"name": "Title"},
    {"name": "Description"},
    {"name": "Module"},
    {"name": "Environment"},
    {"name": "Priority"},
   
    {"name": "Status"},
    {"name": "Assigned To"},
]


def get_default_column_spec(col_index: int) -> dict:
    """Get default column spec - always text type, no options."""
    if 0 <= col_index < len(DEFAULT_COLUMNS):
        raw = DEFAULT_COLUMNS[col_index]
        return {
            "name": str(raw.get("name") or f"Column {col_index + 1}"),
            "type": "text",
            "options": [],
        }

    return {
        "name": f"Column {col_index + 1}",
        "type": "text",
        "options": [],
    }


def ensure_sheet_column_metadata(sheet: Sheet, dry_run: bool = False) -> dict:
    stats = {
        "headers_created": 0,
        "metas_created": 0,
        "metas_sanitized": 0,
    }

    total_cols = int(sheet.col_count or 0)
    if total_cols <= 0:
        return stats

    existing_headers = {
        row.col_index
        for row in SheetHeader.objects.filter(sheet=sheet).only("col_index")
    }
    existing_metas = list(
        SheetColumnMeta.objects.filter(sheet=sheet).order_by("col_index", "id")
    )
    existing_meta_indexes = {row.col_index for row in existing_metas}

    headers_to_create = []
    metas_to_create = []
    metas_to_update = []

    for col_index in range(total_cols):
        spec = get_default_column_spec(col_index)

        if col_index not in existing_headers:
            headers_to_create.append(
                SheetHeader(
                    sheet=sheet,
                    col_index=col_index,
                    name=spec["name"],
                )
            )

        if col_index not in existing_meta_indexes:
            # Always create new metadata as plain text with no options
            metas_to_create.append(
                SheetColumnMeta(
                    sheet=sheet,
                    col_index=col_index,
                    field_type="text",
                    options=[],
                )
            )

    # FIX: Removed the section that was sanitizing existing metadata options
    # This was altering existing column options to match defaults
    # Now existing columns are left untouched - they keep whatever is in the database

    stats["headers_created"] = len(headers_to_create)
    stats["metas_created"] = len(metas_to_create)

    if dry_run:
        return stats

    with transaction.atomic():
        if headers_to_create:
            SheetHeader.objects.bulk_create(headers_to_create)
        if metas_to_create:
            SheetColumnMeta.objects.bulk_create(metas_to_create)
        if metas_to_update:
            SheetColumnMeta.objects.bulk_update(metas_to_update, ["options"])

    return stats