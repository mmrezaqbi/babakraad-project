from django.contrib.sitemaps import Sitemap
from django.urls import reverse


class StaticViewSitemap(Sitemap):
    i18n = True          # برای هر زبان یک URL
    alternates = True    # <xhtml:link hreflang> برای هر URL
    x_default = True     # x-default روی زبان پیش‌فرض
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return ['home']

    def location(self, item):
        return reverse(item)