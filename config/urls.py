from urllib.parse import urlsplit

from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path
from django.utils import translation
from django.views.i18n import set_language

from shop.views import set_currency

from .sitemaps import ProductSitemap, SitePageSitemap, StaticViewSitemap


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        f"Sitemap: {settings.SITE_URL.rstrip('/')}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def switch_language(request):
    """
    set_language ی جنگو فقط وقتی آدرس را ترجمه می‌کند که زبان فعال با پیشوند آدرس یکی باشد
    (تیکت‌های #28567 و #37086). پس اول زبانِ خودِ آدرس next را فعال می‌کنیم.
    """
    next_path = urlsplit(request.POST.get("next", "")).path
    source = translation.get_language_from_path(next_path) or settings.LANGUAGE_CODE
    with translation.override(source):
        return set_language(request)


urlpatterns = [
    path('admin/', admin.site.urls),
    path('i18n/setlang/', switch_language, name='set_language'),
    path('currency/', set_currency, name='set_currency'),
    path('robots.txt', robots_txt),
    path('sitemap.xml', sitemap,
         {'sitemaps': {'static': StaticViewSitemap, 'pages': SitePageSitemap, 'products': ProductSitemap}},
         name='django.contrib.sitemaps.views.sitemap'),
    path('panel/', include('dashboard.urls')),
    # bank return addresses: outside i18n_patterns so they never depend on the visitor's language
    path('payments/', include('payments.urls')),
]

urlpatterns += i18n_patterns(
    path('', include('blog.urls')),
    path('', include('shop.urls')),
    path('cart/', include('cart.urls')),
    path('', include('wishlist.urls')),
    path('orders/', include('orders.urls')),
    path('accounts/', include('accounts.urls')),
    prefix_default_language=True,
)

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)