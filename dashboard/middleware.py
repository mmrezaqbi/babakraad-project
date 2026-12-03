from django.shortcuts import render

from .models import SiteSettings

SKIP = ("/panel/", "/admin/", "/static/", "/media/", "/payments/callback/")


class MaintenanceMiddleware:
    """Show a 503 page to visitors while SiteSettings.maintenance_mode is on (staff still see the site)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if not request.path.startswith(SKIP) and not (user and user.is_authenticated and user.is_staff):
            if SiteSettings.cached().maintenance_mode:
                return render(request, "dashboard/maintenance.html", status=503)
        return self.get_response(request)
