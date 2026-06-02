import json
from io import StringIO
from unittest.mock import patch

from asgiref.sync import async_to_sync

from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.contrib.auth import get_user_model

from .column_defaults import DEFAULT_COLUMNS, ensure_sheet_column_metadata
from .column_ops import reorder_column_atomic
from .consumers import SheetConsumer
from .models import Sheet, SheetColumnMeta, SheetData, SheetHeader
from .views import delete_row, delete_sheet_simple, load_sheet, save_cell, save_cell_style, save_header


class LiveShareColumnIntegrityTests(TestCase):
    from django.contrib.auth import get_user_model

    def setUp(self):
        User = get_user_model()

        # Create user directly (bypass broken create_user signature)
        self.owner = User.objects.create(
            email="testowner@example.com",
            first_name="Test",
            last_name="Owner",
            role="admin",
            is_active=True,
        )

        # Set hashed password properly
        self.owner.set_password("testpass")
        self.owner.save()

        self.factory = RequestFactory()

    # ------------------------------------------------------------------
    # Helper Methods
    # ------------------------------------------------------------------

    def _create_sheet(self, **overrides):
        payload = {
            "name": "Test Sheet",
            "owner": self.owner,  # ✅ REAL USER OBJECT
            "row_count": 1,
            "col_count": len(DEFAULT_COLUMNS),
        }
        payload.update(overrides)
        return Sheet.objects.create(**payload)

    def _owner_request(self, path):
        request = self.factory.get(path)
        request.user = self.owner  # ✅ Real authenticated user
        return request

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------

    def test_default_owner_sheet_is_seeded_with_default_columns(self):
        sheet = self._create_sheet(name="Default Seed Sheet")

        ensure_sheet_column_metadata(sheet)

        headers = list(
            SheetHeader.objects.filter(sheet=sheet).order_by("col_index")
        )
        metas = list(
            SheetColumnMeta.objects.filter(sheet=sheet).order_by("col_index")
        )

        self.assertEqual(len(headers), len(DEFAULT_COLUMNS))
        self.assertEqual(len(metas), len(DEFAULT_COLUMNS))

        for idx, spec in enumerate(DEFAULT_COLUMNS):
            self.assertEqual(headers[idx].name, spec["name"])
            self.assertEqual(metas[idx].field_type, spec["type"])
            self.assertEqual(metas[idx].options, list(spec.get("options", [])))

    # ------------------------------------------------------------------

    def test_load_sheet_repairs_missing_metadata_without_overwriting_existing(self):
        sheet = self._create_sheet(name="Legacy Sheet")

        # Only create column 0 metadata (simulate legacy partial state)
        SheetHeader.objects.create(
            sheet=sheet,
            col_index=0,
            name="My Bugs"
        )

        SheetColumnMeta.objects.create(
            sheet=sheet,
            col_index=0,
            field_type="number",
            options=["1", "2"],  # store as proper list
        )

        request = self._owner_request(f"/load-sheet/{sheet.id}/")
        response = load_sheet(request, sheet.id)

        self.assertEqual(response.status_code, 200)

        payload = json.loads(response.content.decode("utf-8"))
        self.assertEqual(len(payload["columns"]), sheet.col_count)

        headers = {
            h.col_index: h.name
            for h in SheetHeader.objects.filter(sheet=sheet)
        }
        metas = {
            m.col_index: m
            for m in SheetColumnMeta.objects.filter(sheet=sheet)
        }

        # Metadata repaired to full column count
        self.assertEqual(len(headers), sheet.col_count)
        self.assertEqual(len(metas), sheet.col_count)

        # Existing data preserved
        self.assertEqual(headers[0], "My Bugs")
        self.assertEqual(metas[0].field_type, "number")
        self.assertEqual(metas[0].options, ["1", "2"])

        # Missing metadata backfilled
        self.assertEqual(headers[1], DEFAULT_COLUMNS[1]["name"])
        self.assertEqual(metas[5].field_type, "status")
        self.assertEqual(
            metas[5].options,
            DEFAULT_COLUMNS[5]["options"]
        )

    # ------------------------------------------------------------------

    def test_reorder_column_atomic_preserves_header_name_data_mapping(self):
        sheet = self._create_sheet(name="Reorder Sheet", col_count=3)

        headers = ["Bugs", "Priority", "Status"]
        types = ["text", "status", "status"]
        values = ["BUG-1", "High", "Open"]

        for idx in range(3):
            SheetHeader.objects.create(
                sheet=sheet,
                col_index=idx,
                name=headers[idx]
            )
            SheetColumnMeta.objects.create(
                sheet=sheet,
                col_index=idx,
                field_type=types[idx],
                options=[]
            )
            SheetData.objects.create(
                sheet=sheet,
                row_index=0,
                col_index=idx,
                value=values[idx],
                style={}
            )

        result = reorder_column_atomic(sheet.id, 0, 2)
        self.assertTrue(result["ok"], result)

        ordered_headers = list(
            SheetHeader.objects.filter(sheet=sheet)
            .order_by("col_index")
            .values_list("name", flat=True)
        )

        self.assertEqual(
            ordered_headers,
            ["Priority", "Status", "Bugs"]
        )

        ordered_types = list(
            SheetColumnMeta.objects.filter(sheet=sheet)
            .order_by("col_index")
            .values_list("field_type", flat=True)
        )

        self.assertEqual(
            ordered_types,
            ["status", "status", "text"]
        )

        value_map = {
            row.col_index: row.value
            for row in SheetData.objects.filter(
                sheet=sheet,
                row_index=0
            ).order_by("col_index")
        }

        self.assertEqual(
            [value_map[0], value_map[1], value_map[2]],
            ["High", "Open", "BUG-1"]
        )

    # ------------------------------------------------------------------

    def test_backfill_command_dry_run_and_apply(self):
        sheet = self._create_sheet(name="Backfill Sheet", col_count=3)

        # Only create first column metadata
        SheetHeader.objects.create(
            sheet=sheet,
            col_index=0,
            name="Only One"
        )
        SheetColumnMeta.objects.create(
            sheet=sheet,
            col_index=0,
            field_type="text",
            options=[]
        )

        # DRY RUN
        dry_stdout = StringIO()
        call_command(
            "backfill_liveshare_columns",
            "--dry-run",
            stdout=dry_stdout
        )

        dry_output = dry_stdout.getvalue()
        self.assertIn("DRY-RUN", dry_output)

        self.assertEqual(
            SheetHeader.objects.filter(sheet=sheet).count(),
            1
        )
        self.assertEqual(
            SheetColumnMeta.objects.filter(sheet=sheet).count(),
            1
        )

        # APPLY
        apply_stdout = StringIO()
        call_command(
            "backfill_liveshare_columns",
            stdout=apply_stdout
        )

        apply_output = apply_stdout.getvalue()
        self.assertIn("Backfill complete.", apply_output)

        self.assertEqual(
            SheetHeader.objects.filter(sheet=sheet).count(),
            3
        )
        self.assertEqual(
            SheetColumnMeta.objects.filter(sheet=sheet).count(),
            3
        )

class LiveShareRealtimeFallbackTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create(
            email="realtime-owner@example.com",
            first_name="Realtime",
            last_name="Owner",
            role="admin",
            is_active=True,
        )
        self.owner.set_password("testpass")
        self.owner.save()
        self.factory = RequestFactory()

    def _create_sheet(self, **overrides):
        payload = {
            "name": "Realtime Sheet",
            "owner": self.owner,
            "row_count": 1,
            "col_count": len(DEFAULT_COLUMNS),
        }
        payload.update(overrides)
        return Sheet.objects.create(**payload)

    def _owner_post(self, path, payload):
        request = self.factory.post(
            path,
            data=json.dumps(payload),
            content_type="application/json",
        )
        request.user = self.owner
        return request

    def test_save_cell_http_fallback_broadcasts_cell_updated(self):
        sheet = self._create_sheet(name="Save Cell Broadcast")

        with patch("liveshare.views._broadcast_sheet_group_event") as broadcast:
            response = save_cell(
                self._owner_post(
                    "/save-cell/",
                    {"sheet_id": sheet.id, "row": 0, "col": 0, "value": "BUG-42"},
                )
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            SheetData.objects.get(sheet=sheet, row_index=0, col_index=0).value,
            "BUG-42",
        )
        broadcast.assert_called_once_with(
            sheet.id,
            {
                "type": "cell_updated",
                "sheet_id": sheet.id,
                "row": 0,
                "col": 0,
                "value": "BUG-42",
            },
        )

    def test_save_header_http_fallback_broadcasts_header_updated(self):
        sheet = self._create_sheet(name="Save Header Broadcast")

        with patch("liveshare.views._broadcast_sheet_group_event") as broadcast:
            response = save_header(
                self._owner_post(
                    "/save-header/",
                    {"sheet_id": sheet.id, "col": 0, "name": "Ticket ID"},
                )
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            SheetHeader.objects.get(sheet=sheet, col_index=0).name,
            "Ticket ID",
        )
        broadcast.assert_called_once_with(
            sheet.id,
            {
                "type": "header_updated",
                "sheet_id": sheet.id,
                "col": 0,
                "name": "Ticket ID",
            },
        )

    def test_save_cell_style_http_fallback_broadcasts_style_update(self):
        sheet = self._create_sheet(name="Save Style Broadcast")
        style = {"fontWeight": "bold"}

        with patch("liveshare.views._broadcast_sheet_group_event") as broadcast:
            response = save_cell_style(
                self._owner_post(
                    "/save-cell-style/",
                    {"sheet_id": sheet.id, "row": 0, "col": 0, "style": style},
                )
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            SheetData.objects.get(sheet=sheet, row_index=0, col_index=0).style,
            style,
        )
        broadcast.assert_called_once_with(
            sheet.id,
            {
                "type": "cell_style_updated",
                "sheet_id": sheet.id,
                "row": 0,
                "col": 0,
                "style": style,
            },
        )

    def test_delete_row_http_fallback_broadcasts_row_deleted(self):
        sheet = self._create_sheet(name="Delete Row Broadcast", row_count=2)
        SheetData.objects.create(sheet=sheet, row_index=1, col_index=0, value="BUG-99", style={})

        with patch("liveshare.views._broadcast_sheet_group_event") as broadcast:
            response = delete_row(
                self._owner_post("/delete-row/", {"sheet_id": sheet.id})
            )

        sheet.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sheet.row_count, 1)
        self.assertFalse(SheetData.objects.filter(sheet=sheet, row_index=1).exists())
        broadcast.assert_called_once_with(
            sheet.id,
            {
                "type": "row_deleted",
                "sheet_id": sheet.id,
                "row_count": 1,
            },
        )

    def test_delete_sheet_notifies_connected_clients(self):
        sheet = self._create_sheet(name="Delete Sheet Broadcast")

        with patch("liveshare.views._broadcast_sheet_group_event") as broadcast:
            response = delete_sheet_simple(
                self._owner_post("/delete-sheet-simple/", {"sheet_id": sheet.id})
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Sheet.objects.filter(id=sheet.id).exists())
        broadcast.assert_called_once_with(
            sheet.id,
            {
                "type": "sheet_deleted",
                "sheet_id": sheet.id,
            },
        )

    def test_consumer_delete_row_db_rejects_last_row(self):
        sheet = self._create_sheet(name="Consumer Last Row Guard", row_count=1)
        consumer = SheetConsumer()
        consumer.sheet_id = sheet.id

        result = async_to_sync(consumer._delete_row_db)()

        sheet.refresh_from_db()
        self.assertEqual(sheet.row_count, 1)
        self.assertEqual(
            result,
            {
                "ok": False,
                "row_count": 1,
                "error": "Cannot delete last row",
            },
        )
