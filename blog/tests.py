from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import translation


@override_settings(SITE_URL="https://example.com")
class MultilingualTests(TestCase):
    def setUp(self):
        # Requests to /en/ or /ar/ leave that language active; don't leak it into later tests.
        self.addCleanup(translation.activate, settings.LANGUAGE_CODE)

    def test_robots_txt_points_to_the_sitemap(self):
        r = self.client.get("/robots.txt")
        self.assertContains(r, "Sitemap: https://example.com/sitemap.xml")

    def test_home_has_canonical_and_hreflang_for_every_language(self):
        for lang in ("fa", "en", "ar"):
            r = self.client.get(f"/{lang}/?utm_source=torob")
            self.assertContains(r, f'<link rel="canonical" href="https://example.com/{lang}/">', html=True)
            for other in ("fa", "en", "ar"):
                self.assertContains(
                    r, f'<link rel="alternate" hreflang="{other}" href="https://example.com/{other}/">', html=True)
            self.assertContains(
                r, '<link rel="alternate" hreflang="x-default" href="https://example.com/fa/">', html=True)

    def test_language_switcher_is_available_on_desktop_and_mobile(self):
        r = self.client.get("/en/")
        self.assertContains(r, 'action="/i18n/setlang/"', count=3)  # top bar, mobile, popup

    def test_switching_language_redirects_and_remembers_the_choice(self):
        r = self.client.post("/i18n/setlang/", {"language": "ar", "next": "/fa/cart/"})
        self.assertRedirects(r, "/ar/cart/", fetch_redirect_response=False)
        self.assertEqual(r.cookies["bk_lang"].value, "ar")

    def test_switching_works_when_browser_language_differs_from_the_page(self):
        r = self.client.post("/i18n/setlang/", {"language": "ar", "next": "/fa/cart/?x=1"},
                             headers={"Accept-Language": "en"})
        self.assertRedirects(r, "/ar/cart/?x=1", fetch_redirect_response=False)
