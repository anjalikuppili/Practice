from django.urls import path
from . import views

app_name = "media_manager"

urlpatterns = [
    path("media-manager/", views.media_dashboard, name="dashboard"),
    path("folder/<path:folder_name>/", views.folder_files, name="folder_files"),
    path("delete-file/", views.delete_file, name="delete_file"),
    path("delete-multiple/", views.delete_multiple_files, name="delete_multiple_files"),
]
