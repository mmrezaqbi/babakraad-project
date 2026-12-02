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
