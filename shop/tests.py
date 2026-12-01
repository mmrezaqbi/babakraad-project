from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import Color, Product, ProductVariant, Size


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