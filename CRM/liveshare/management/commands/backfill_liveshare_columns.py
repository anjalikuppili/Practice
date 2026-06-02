from django.core.management.base import BaseCommand

from liveshare.column_defaults import ensure_sheet_column_metadata
from liveshare.models import Sheet


class Command(BaseCommand):
    help = "Backfill missing LiveShare SheetHeader/SheetColumnMeta rows and sanitize meta options."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            dest="dry_run",
            help="Report changes without writing to the database.",
        )

    def handle(self, *args, **options):
        dry_run = bool(options.get("dry_run"))

        totals = {
            "sheets_scanned": 0,
            "sheets_changed": 0,
            "headers_created": 0,
            "metas_created": 0,
            "metas_sanitized": 0,
        }

        for sheet in Sheet.objects.order_by("id").iterator(chunk_size=200):
            stats = ensure_sheet_column_metadata(sheet, dry_run=dry_run)
            totals["sheets_scanned"] += 1
            totals["headers_created"] += stats["headers_created"]
            totals["metas_created"] += stats["metas_created"]
            totals["metas_sanitized"] += stats["metas_sanitized"]

            if stats["headers_created"] or stats["metas_created"] or stats["metas_sanitized"]:
                totals["sheets_changed"] += 1

        mode = "DRY-RUN" if dry_run else "APPLY"
        self.stdout.write(f"[{mode}] LiveShare column backfill summary")
        self.stdout.write(f"sheets_scanned={totals['sheets_scanned']}")
        self.stdout.write(f"sheets_changed={totals['sheets_changed']}")
        self.stdout.write(f"headers_created={totals['headers_created']}")
        self.stdout.write(f"metas_created={totals['metas_created']}")
        self.stdout.write(f"metas_sanitized={totals['metas_sanitized']}")

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run complete. No data was written."))
        else:
            self.stdout.write(self.style.SUCCESS("Backfill complete."))
