from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import translation

from .currency import choose_currency
from .models import Category, Color, Product, ProductPrice, ProductVariant, Size


class TranslationTests(TestCase):
    def setUp(self):
        self.addCleanup(translation.activate, "fa")
        self.p = Product.objects.create(
            name="شال", price=Decimal("1000"), name_en="Silk Shawl",
            description="<p>توضیح فارسی</p>", description_en="<p>English text</p>",
            seo_title="عنوان سئو", meta_description="توضیح متا")
        self.c = Category.objects.create(name="زنانه", name_ar="نسائي", description="فارسی")

    def test_text_follows_the_active_language(self):
        with translation.override("en"):
            self.assertEqual(self.p.localized_name, "Silk Shawl")
            self.assertIn("English text", self.p.description_html)
        with translation.override("fa"):
            self.assertEqual(self.p.localized_name, "شال")
            self.assertIn("توضیح فارسی", self.p.description_html)

    def test_empty_translation_falls_back_to_persian(self):
        with translation.override("ar"):
            self.assertEqual(self.p.localized_name, "شال")        # no Arabic name yet
            self.assertEqual(self.p.seo_title_or_name, "عنوان سئو")
            self.assertEqual(self.p.meta_description_or_excerpt, "توضیح متا")
            self.assertEqual(self.c.localized_name, "نسائي")      # translated
            self.assertEqual(self.c.localized_description, "فارسی")  # not translated
        with translation.override("en"):
            self.assertEqual(self.c.localized_name, "زنانه")

    def test_seo_title_falls_back_to_the_translated_name(self):
        p = Product.objects.create(name="کیف", name_en="Bag", price=Decimal("1"))
        with translation.override("en"):
            self.assertEqual(p.seo_title_or_name, "Bag")


class VariantTests(TestCase):
    def setUp(self):
        self.s, self.m = Size.objects.create(name="S", order=1), Size.objects.create(name="M", order=2)
        self.black, self.white = Color.objects.create(name="مشکی"), Color.objects.create(name="سفید")
        self.p = Product.objects.create(name="مانتو", price=Decimal("1000"))

    def test_black_s_and_black_m_have_separate_stock(self):
        ProductVariant.objects.create(product=self.p, color=self.black, size=self.s, stock=5)
        ProductVariant.objects.create(product=self.p, color=self.black, size=self.m, stock=2)
        self.assertEqual(ProductVariant.objects.get(color=self.black, size=self.s).stock, 5)
        self.assertEqual(ProductVariant.objects.get(color=self.black, size=self.m).stock, 2)
        self.assertEqual(self.p.total_stock, 7)
        self.assertTrue(self.p.in_stock)

    def test_duplicate_combination_is_rejected_everywhere(self):
        ProductVariant.objects.create(product=self.p, color=self.black, size=self.s, stock=1)
        dup = ProductVariant(product=self.p, color=self.black, size=self.s, stock=3)
        with self.assertRaises(ValidationError):
            dup.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductVariant.objects.create(product=self.p, color=self.black, size=self.s, stock=3)
        # NULL-based combinations are protected too (size only / plain)
        ProductVariant.objects.create(product=self.p, size=self.m, stock=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductVariant.objects.create(product=self.p, size=self.m, stock=1)

    def test_product_options_follow_variants(self):
        v1 = ProductVariant.objects.create(product=self.p, color=self.black, size=self.s, stock=1)
        ProductVariant.objects.create(product=self.p, color=self.white, size=self.m, stock=1)
        self.assertEqual({x.name for x in self.p.sizes.all()}, {"S", "M"})
        self.assertEqual({x.name for x in self.p.colors.all()}, {"مشکی", "سفید"})
        v1.delete()
        self.assertEqual({x.name for x in self.p.sizes.all()}, {"M"})

    def test_generate_variants_creates_missing_combinations_only(self):
        self.p.sizes.add(self.s, self.m); self.p.colors.add(self.black)
        self.assertEqual(self.p.generate_variants(), 2)
        ProductVariant.objects.filter(size=self.s).update(stock=9)
        self.assertEqual(self.p.generate_variants(), 0)  # nothing new, stock untouched
        self.assertEqual(ProductVariant.objects.get(size=self.s).stock, 9)
        self.assertEqual(Product.objects.create(name="x", price=1).generate_variants(), 0)

    def test_stock_not_tracked_without_variants_and_inactive_variants_do_not_count(self):
        self.assertIsNone(self.p.total_stock)
        self.assertTrue(self.p.in_stock)
        ProductVariant.objects.create(product=self.p, color=self.black, size=self.s, stock=4, is_active=False)
        self.assertEqual(self.p.total_stock, 0)
        self.assertFalse(self.p.in_stock)

    def test_variants_data_for_templates(self):
        ProductVariant.objects.create(product=self.p, color=self.black, size=self.s, stock=3)
        self.assertEqual(self.p.variants_data, [{"size": self.s.pk, "color": self.black.pk, "stock": 3}])

    def test_admin_product_page_with_inline_and_generate_action(self):
        get_user_model().objects.create_superuser("admin", "a@a.com", "pw")
        self.client.login(username="admin", password="pw")
        self.assertEqual(self.client.get(f"/admin/shop/product/{self.p.pk}/change/").status_code, 200)
        self.p.sizes.add(self.s); self.p.colors.add(self.black)
        r = self.client.post("/admin/shop/product/", {"action": "generate_variants", "_selected_action": [self.p.pk]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.p.variants.count(), 1)


class CurrencyTests(TestCase):
    def setUp(self):
        self.p = Product.objects.create(name="شال", price=Decimal("1000000"), discount_percent=15)

    def test_each_language_offers_its_own_currencies(self):
        self.assertEqual(choose_currency("fa"), "IRT")
        self.assertEqual(choose_currency("en", "KWD"), "USD")
        self.assertEqual(choose_currency("ar"), "OMR")
        self.assertEqual(choose_currency("ar", "IQD"), "IQD")

    def test_toman_price_comes_from_the_product(self):
        self.assertEqual(self.p.price_in("IRT"), (Decimal("1000000"), Decimal("850000")))

    def test_missing_currency_price_is_none(self):
        self.assertIsNone(self.p.price_in("USD"))

    def test_discount_is_rounded_to_the_currency(self):
        ProductPrice.objects.create(product=self.p, currency="KWD", price=Decimal("3.999"))
        ProductPrice.objects.create(product=self.p, currency="USD", price=Decimal("12.99"))
        self.assertEqual(self.p.price_in("KWD")[1], Decimal("3.399"))
        self.assertEqual(self.p.price_in("USD")[1], Decimal("11.04"))

    def test_special_price_wins_over_percent(self):
        ProductPrice.objects.create(product=self.p, currency="OMR", price=Decimal("5"), special_price=Decimal("4"))
        self.assertEqual(self.p.price_in("OMR"), (Decimal("5"), Decimal("4")))

    def test_too_many_decimals_and_duplicates_are_rejected(self):
        with self.assertRaises(ValidationError):
            ProductPrice(product=self.p, currency="USD", price=Decimal("1.999")).full_clean()
        ProductPrice.objects.create(product=self.p, currency="USD", price=Decimal("1"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductPrice.objects.create(product=self.p, currency="USD", price=Decimal("2"))


class LanguageImageTests(TestCase):
    """Each language shows its own picture; a missing one falls back to the default (Persian) picture."""

    def setUp(self):
        self.addCleanup(translation.activate, "fa")
        self.p = Product.objects.create(
            name="شال", price=Decimal("1000"),
            featured_image="products/featured/fa.jpg", featured_image_en="products/featured/en/en.jpg")

    def test_featured_image_follows_the_active_language(self):
        with translation.override("fa"):
            self.assertEqual(self.p.localized_featured_image.name, "products/featured/fa.jpg")
        with translation.override("en"):
            self.assertEqual(self.p.localized_featured_image.name, "products/featured/en/en.jpg")

    def test_missing_language_image_falls_back_to_default(self):
        with translation.override("ar"):                      # no Arabic picture uploaded
            self.assertEqual(self.p.localized_featured_image.name, "products/featured/fa.jpg")

    def test_gallery_image_and_alt_per_language(self):
        from .models import ProductImage
        g = ProductImage.objects.create(product=self.p, image="products/gallery/fa.jpg", alt_text="شال ابریشم",
                                        image_ar="products/gallery/ar/ar.jpg", alt_text_ar="وشاح")
        with translation.override("ar"):
            self.assertEqual(g.localized_image.name, "products/gallery/ar/ar.jpg")
            self.assertEqual(g.localized_alt, "وشاح")
        with translation.override("en"):                      # nothing English: Persian picture + Persian alt
            self.assertEqual(g.localized_image.name, "products/gallery/fa.jpg")
            self.assertEqual(g.localized_alt, "شال ابریشم")

    def test_display_image_uses_gallery_when_there_is_no_featured_image(self):
        from .models import ProductImage
        p = Product.objects.create(name="کیف", price=Decimal("1"))
        self.assertIsNone(p.display_image)
        ProductImage.objects.create(product=p, image="products/gallery/bag.jpg", image_en="products/gallery/en/bag.jpg")
        with translation.override("en"):
            self.assertEqual(p.display_image.name, "products/gallery/en/bag.jpg")
        with translation.override("fa"):
            self.assertEqual(p.display_image.name, "products/gallery/bag.jpg")


class ProductPageTests(TestCase):
    """The product page reads everything from the database and every product is linked to it."""

    def setUp(self):
        from django.conf import settings
        self.addCleanup(translation.activate, settings.LANGUAGE_CODE)
        self.cat = Category.objects.create(name="زنانه", name_en="Women")
        self.s, self.m = Size.objects.create(name="S", order=1), Size.objects.create(name="M", order=2)
        self.black = Color.objects.create(name="مشکی", hex_code="#000000")
        self.p = Product.objects.create(
            name="ست ورزشی", name_en="Sport Set", price=Decimal("1000"), special_price=Decimal("800"),
            description="<p>توضیح <b>فارسی</b></p>", description_en="<p>English text</p>",
            fabric="پنبه", piece_count=2, featured_image="products/featured/fa.jpg",
            featured_image_en="products/featured/en/en.jpg")
        self.p.categories.add(self.cat)
        ProductVariant.objects.create(product=self.p, size=self.s, color=self.black, stock=3)
        ProductVariant.objects.create(product=self.p, size=self.m, color=self.black, stock=0)
        ProductPrice.objects.create(product=self.p, currency="USD", price=Decimal("20"))

    def url(self, lang="fa"):
        with translation.override(lang):
            return self.p.get_absolute_url()

    def test_url_is_per_language_and_uses_the_unicode_slug(self):
        self.assertTrue(self.url("fa").startswith("/fa/product/"))
        self.assertTrue(self.url("en").startswith("/en/product/"))
        self.assertEqual(self.client.get(self.url("fa")).status_code, 200)

    def test_page_shows_database_content_in_persian(self):
        r = self.client.get(self.url("fa"))
        self.assertContains(r, "ست ورزشی")
        self.assertContains(r, "<b>فارسی</b>", html=False)          # description is trusted HTML
        self.assertContains(r, "پنبه")
        self.assertContains(r, "products/featured/fa.jpg")
        self.assertContains(r, "800")                                 # price to pay (special price)
        self.assertContains(r, f'action="/fa/cart/add/{self.p.pk}/"')

    def test_page_follows_language_text_image_and_currency(self):
        r = self.client.get(self.url("en"))
        self.assertContains(r, "Sport Set")
        self.assertContains(r, "English text")
        self.assertContains(r, "products/featured/en/en.jpg")
        self.assertNotContains(r, "products/featured/fa.jpg")
        self.assertContains(r, "USD")

    def test_not_priced_in_currency_cannot_be_bought(self):
        ProductPrice.objects.filter(product=self.p).delete()
        r = self.client.get(self.url("en"))
        self.assertContains(r, "Not priced in this currency.")
        self.assertContains(r, 'id="add-btn" disabled')

    def test_stock_data_for_the_variant_picker(self):
        r = self.client.get(self.url("fa"))
        data = r.context["stock_data"]
        self.assertTrue(data["tracked"])
        self.assertEqual(sorted(v["stock"] for v in data["variants"]), [0, 3])
        self.assertContains(r, 'class="btn-check" name="size"', count=2)    # S and M
        self.assertContains(r, 'class="btn-check" name="color"', count=1)

    def test_inactive_or_unknown_products_are_404(self):
        self.assertEqual(self.client.get("/fa/product/nope/").status_code, 404)
        self.p.is_active = False
        self.p.save()
        self.assertEqual(self.client.get(self.url("fa")).status_code, 404)

    def test_seo_head(self):
        r = self.client.get(self.url("fa"))
        self.assertContains(r, 'rel="canonical"')
        self.assertContains(r, 'hreflang="en"')
        self.assertContains(r, '"@type": "Product"')
        self.assertContains(r, '"priceCurrency": "IRR"')             # Toman is sent as Rial (x10)
        self.assertContains(r, '"price": "8000.00"')

    def test_size_chart_and_related_products(self):
        from .models import SizeChartRow
        SizeChartRow.objects.create(product=self.p, size="S", chest="90", waist="")
        other = Product.objects.create(name="شلوار", price=Decimal("500"))
        other.categories.add(self.cat)
        r = self.client.get(self.url("fa"))
        self.assertEqual(r.context["size_chart"]["columns"], ["Chest"])   # only columns that have data
        self.assertEqual([c.product for c in r.context["related"]], [other])
        self.assertContains(r, other.get_absolute_url())

    def test_add_to_cart_from_the_page_form(self):
        r = self.client.post(f"/fa/cart/add/{self.p.pk}/",
                             {"size": self.s.pk, "color": self.black.pk, "quantity": 2, "next": self.url("fa")})
        self.assertRedirects(r, self.url("fa"))
        r = self.client.get("/fa/cart/")
        self.assertContains(r, self.url("fa"))                       # cart line links back to the product

    def test_home_cart_and_sitemap_link_to_the_product(self):
        self.client.post(f"/fa/cart/add/{self.p.pk}/", {"size": self.s.pk, "color": self.black.pk})
        self.assertContains(self.client.get("/fa/"), self.url("fa"))
        self.assertContains(self.client.get("/fa/cart/"), self.url("fa"))
        sitemap = self.client.get("/sitemap.xml").content.decode()
        self.assertIn("/product/", sitemap)
        self.assertIn("/en/product/", sitemap)                       # one URL per language


class SizeColorTranslationTests(TestCase):
    def test_localized_name_uses_translation_and_falls_back_to_persian(self):
        color = Color.objects.create(name="سبز", name_en="Green")
        size = Size.objects.create(name="فری", name_en="Free size", name_ar="مقاس واحد")
        with translation.override("en"):
            self.assertEqual(color.localized_name, "Green")
            self.assertEqual(size.localized_name, "Free size")
        with translation.override("ar"):
            self.assertEqual(color.localized_name, "سبز")      # no Arabic name -> Persian
            self.assertEqual(size.localized_name, "مقاس واحد")
        with translation.override("fa"):
            self.assertEqual(color.localized_name, "سبز")
