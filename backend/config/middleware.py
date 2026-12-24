from django.middleware.security import SecurityMiddleware

from config.views import health_check


class LivenessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.add_security_headers = SecurityMiddleware(get_response).process_response

    def __call__(self, request):
        if request.path == request.path_info == "/health/":
            if request.method not in ("GET", "HEAD"):
                request.get_host()
            return self.add_security_headers(request, health_check(request))
        return self.get_response(request)
