from django.shortcuts import render

from dashboard.models import AboutPage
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