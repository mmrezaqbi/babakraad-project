from django.http import Http404
from django.shortcuts import get_object_or_404, render

from dashboard.models import AboutPage, SitePage
from shop.currency import get_currency

from .homepage import build_home


def homePage(request):
    return render(request, 'index.html', build_home(get_currency(request)))


def about_page(request):
    """templates/about.html: texts, features, stats and testimonials all come from the panel (AboutPage)."""
    about = AboutPage.load()
    return render(request, "about.html", {
        "about": about,
        "features": list(about.features.filter(is_active=True)) if about.show_features else [],
        "stats": list(about.stats.filter(is_active=True)) if about.show_stats else [],
        "testimonials": list(about.testimonials.filter(is_active=True)) if about.show_testimonials else [],
    })


def site_page(request, slug):
    """templates/page.html: a page created in the panel (محتوا › برگه‌های سایت). Unpublished pages are staff-only."""
    page = get_object_or_404(SitePage, slug=slug)
    user = request.user
    if not page.is_active and not (user.is_authenticated and user.is_staff):
        raise Http404
    return render(request, "page.html", {"page": page})