import hashlib

class SafeAPICacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if request.method != "GET":
            return response

        if response.status_code != 200:
            return response

        path = request.path

        if path.startswith(("/admin", "/ws")):
            return response

        content_type = response.get("Content-Type", "")

        #  CRITICAL FIX: skip HTML pages
        if "text/html" in content_type:
            return response

        # Only cache API/JSON responses
        if request.user.is_authenticated:
            response["Cache-Control"] = "private, max-age=10"
        else:
            response["Cache-Control"] = "public, max-age=60"

        if hasattr(response, "content"):
            response["ETag"] = hashlib.md5(response.content).hexdigest()

        return response