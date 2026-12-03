from django.contrib.sitemaps import Sitemap
from django.urls import reverse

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