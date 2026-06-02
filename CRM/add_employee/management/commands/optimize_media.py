import os
from django.core.management.base import BaseCommand
from django.conf import settings
from PIL import Image


class Command(BaseCommand):
    help = "Optimize all media images (resize + compress)"

    def handle(self, *args, **kwargs):
        media_root = settings.MEDIA_ROOT

        total = 0
        optimized = 0

        for root, dirs, files in os.walk(media_root):
            for file in files:
                if file.lower().endswith((".png", ".jpg", ".jpeg")):
                    total += 1
                    path = os.path.join(root, file)

                    try:
                        size_before = os.path.getsize(path)

                        # Skip already small images (<200KB)
                        if size_before < 200 * 1024:
                            continue

                        img = Image.open(path)

                        # Resize (IMPORTANT)
                        img.thumbnail((500, 500))

                        # Convert PNG safely
                        if img.mode in ("RGBA", "P"):
                            img = img.convert("RGB")

                        img.save(path, quality=80, optimize=True)

                        size_after = os.path.getsize(path)

                        self.stdout.write(
                            f"Optimized: {file} | {round(size_before/1024)}KB → {round(size_after/1024)}KB"
                        )

                        optimized += 1

                    except Exception as e:
                        self.stdout.write(f"Error: {file} -> {e}")

        self.stdout.write(f"\nDone! Optimized {optimized}/{total} images.")