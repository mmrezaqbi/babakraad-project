from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from dashboard.models import SitePage
from shop.models import Product


class StaticViewSitemap(Sitemap):
    i18n = True          # برای هر زبان یک URL
    alternates = True    # <xhtml:link hreflang> برای هر URL
    x_default = True     # x-default روی زبان پیش‌فرض
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return ['home', 'about']

    def location(self, item):
        return reverse(item)


class SitePageSitemap(Sitemap):
    """Pages created in the panel; unpublished and noindex pages are left out."""
    i18n = True
    alternates = True
    x_default = True
    changefreq = 'monthly'
    priority = 0.5

    def items(self):
        return SitePage.objects.filter(is_active=True, noindex=False).order_by('order', 'pk')

    def lastmod(self, obj):
        return obj.updated_at


class ProductSitemap(Sitemap):
    i18n = True
    alternates = True
    x_default = True
    changefreq = 'weekly'
    priority = 0.9

    def items(self):
        return Product.objects.filter(is_active=True).order_by('pk')

    def lastmod(self, obj):
        return obj.updated_at