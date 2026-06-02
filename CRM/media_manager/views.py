import os
from pathlib import Path

from django.conf import settings
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render
from django.views.decorators.http import require_POST
from django.apps import apps  
from django.conf import settings

def is_media_manager(user):
    if not user.is_authenticated:
        return False

    # Production restriction
    if not settings.DEBUG:
        return user.email and user.email.lower() == "harshithagudela@gmail.com"


    # Local / development
    return True

#  NEW HELPER (CORE FIX)
def delete_file_from_db(file_relative_path):
    """
    Try to find and delete any model instance that references this file.
    Works across all models with FileField/ImageField.
    """
    try:
        for model in apps.get_models():
            for field in model._meta.fields:
                if field.get_internal_type() in ["FileField", "ImageField"]:
                    filter_kwargs = {field.name: file_relative_path}
                    obj = model.objects.filter(**filter_kwargs).first()

                    if obj:
                        # delete via Django storage (important)
                        file_field = getattr(obj, field.name)
                        file_field.delete(save=False)
                        obj.delete()
                        return True
    except Exception:
        pass

    return False


def format_size(num_bytes):
    if num_bytes < 1024:
        return f"{num_bytes} B"
    elif num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.2f} KB"
    elif num_bytes < 1024 * 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    else:
        return f"{num_bytes / (1024 * 1024 * 1024):.2f} GB"


def folder_stats(folder_path):
    total_size = 0
    total_files = 0

    for root, dirs, files in os.walk(folder_path):
        for f in files:
            fp = os.path.join(root, f)
            try:
                total_size += os.path.getsize(fp)
                total_files += 1
            except Exception:
                pass

    return total_files, total_size


def get_file_icon(filename):
    ext = filename.lower().split(".")[-1]

    if ext in ["jpg", "jpeg", "png", "gif", "webp"]:
        return "fa-regular fa-image"
    if ext in ["mp4", "mkv", "avi", "mov", "webm"]:
        return "fa-solid fa-film"
    if ext in ["pdf"]:
        return "fa-regular fa-file-pdf"
    if ext in ["doc", "docx"]:
        return "fa-regular fa-file-word"
    if ext in ["xls", "xlsx"]:
        return "fa-regular fa-file-excel"
    if ext in ["ppt", "pptx"]:
        return "fa-regular fa-file-powerpoint"
    if ext in ["zip", "rar", "7z", "tar", "gz"]:
        return "fa-solid fa-file-zipper"
    if ext in ["txt", "log"]:
        return "fa-regular fa-file-lines"

    return "fa-regular fa-file"


def media_dashboard(request):
    if not is_media_manager(request.user):
        return HttpResponseForbidden("Not allowed")

    media_root = Path(settings.MEDIA_ROOT)

    folders = []
    total_files_all = 0
    total_size_all = 0

    if media_root.exists():
        for item in media_root.iterdir():
            if item.is_dir():
                files_count, folder_size = folder_stats(item)

                total_files_all += files_count
                total_size_all += folder_size

                folders.append({
                    "name": item.name,
                    "files_count": files_count,
                    "size": format_size(folder_size),
                })

    folders.sort(key=lambda x: x["files_count"], reverse=True)

    context = {
        "folders": folders,
        "total_folders": len(folders),
        "total_files": total_files_all,
        "total_size": format_size(total_size_all),
    }
    return render(request, "media_dashboard.html", context)


def folder_files(request, folder_name):
    if not is_media_manager(request.user):
        return HttpResponseForbidden("Not allowed")

    folder_path = Path(settings.MEDIA_ROOT) / folder_name

    if not folder_path.exists() or not folder_path.is_dir():
        return HttpResponseForbidden("Invalid folder")

    files_data = []

    for item in folder_path.iterdir():
        if item.is_file():
            try:
                size_bytes = item.stat().st_size
            except Exception:
                size_bytes = 0

            files_data.append({
                "name": item.name,
                "size": format_size(size_bytes),
                "size_bytes": size_bytes,
                "icon": get_file_icon(item.name),
            })

    files_data.sort(key=lambda x: x["size_bytes"], reverse=True)

    context = {
        "folder_name": folder_name,
        "files": files_data,
        "total_files": len(files_data),
    }
    return render(request, "folder_files.html", context)


@require_POST
def delete_file(request):
    if not is_media_manager(request.user):
        return JsonResponse({"success": False, "error": "Not allowed"}, status=403)

    folder = request.POST.get("folder")
    filename = request.POST.get("filename")

    if not folder or not filename:
        return JsonResponse({"success": False, "error": "Missing folder or filename"}, status=400)

    file_relative_path = f"{folder}/{filename}"
    file_path = Path(settings.MEDIA_ROOT) / file_relative_path

    if not file_path.exists() or not file_path.is_file():
        return JsonResponse({"success": False, "error": "File not found"}, status=404)

    try:
        # ✅ NEW: Try DB delete first
        delete_file_from_db(file_relative_path)

        # ✅ Fallback: ensure file removed
        if file_path.exists():
            file_path.unlink()

        return JsonResponse({"success": True})

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_POST
def delete_multiple_files(request):
    if not is_media_manager(request.user):
        return JsonResponse({"success": False, "error": "Not allowed"}, status=403)

    folder = request.POST.get("folder")
    filenames = request.POST.getlist("filenames[]")

    if not folder or not filenames:
        return JsonResponse({"success": False, "error": "No files selected"}, status=400)

    deleted = 0
    failed = []

    for name in filenames:
        file_relative_path = f"{folder}/{name}"
        file_path = Path(settings.MEDIA_ROOT) / file_relative_path

        try:
            if file_path.exists() and file_path.is_file():
                # ✅ NEW: DB delete
                delete_file_from_db(file_relative_path)

                # ✅ Fallback
                if file_path.exists():
                    file_path.unlink()

                deleted += 1
            else:
                failed.append(name)
        except Exception:
            failed.append(name)

    return JsonResponse({
        "success": True,
        "deleted": deleted,
        "failed": failed
    })