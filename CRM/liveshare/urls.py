from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("liveshare/", views.liveshare, name="liveshare"),
    path("create-sheet/", views.create_sheet, name="create_sheet"),
    path("save-cell/", views.save_cell, name="save_cell"),
    path("save-header/", views.save_header, name="save_header"),
    path("save-column-type/", views.save_column_type, name="save_column_type"),
    path("add-row/", views.add_row, name="add_row"),
    path("delete-row/", views.delete_row, name="delete_row"),
    path("delete-column/", views.delete_column, name="delete_column"),
    path("load-sheet/<int:sheet_id>/", views.load_sheet, name="load_sheet"),
    path("export-sheet/<int:sheet_id>/", views.export_sheet, name="export_sheet"),
    path("add-sheet-simple/", views.add_sheet_simple, name="add_sheet_simple"),
    path("delete-workbook/<int:workbook_id>/", views.delete_workbook),
    path("delete-sheet-simple/", views.delete_sheet_simple, name="delete_sheet_simple"),
    path("delete-multiple-sheets/", views.delete_multiple_sheets),
    path("rename-sheet-simple/", views.rename_sheet_simple, name="rename_sheet_simple"),
    path("insert-column-at/", views.insert_column_at, name="insert_column_at"),
    path("delete-column-at/", views.delete_column_at, name="delete_column_at"),
    path("reorder-column/", views.reorder_column, name="reorder_column"),
    path("import-sheet/", views.import_sheet, name="import_sheet"),
    path("import-status/<int:job_id>/", views.import_status, name="import_status"),
    path("export-excel/<int:sheet_id>/", views.export_excel, name="export_excel"),
    path("save-cell-style/", views.save_cell_style, name="save_cell_style"),
    path("get-sheets/", views.get_sheets, name="get_sheets"),

    path("create-share-link/", views.create_share_link, name="liveshare_create_share_link"),
    path("share/<str:token>/", views.open_share_link, name="liveshare_share_open"),
    path("share/<str:token>/verify/", views.verify_share_password, name="liveshare_share_verify"),
    path("share/<str:token>/revoke/", views.revoke_share_link, name="liveshare_share_revoke"),


    path("admin-liveshare-sheets/", RedirectView.as_view(url="/liveshare/", permanent=False)),
    path("employee-liveshare-sheets/", RedirectView.as_view(url="/liveshare/", permanent=False)),
    path("manager-liveshare-sheets/", RedirectView.as_view(url="/liveshare/", permanent=False)),
    path("telecaller-liveshare-sheets/", RedirectView.as_view(url="/liveshare/", permanent=False)),
    path("trainee-liveshare-sheets/", RedirectView.as_view(url="/liveshare/", permanent=False)),

]
