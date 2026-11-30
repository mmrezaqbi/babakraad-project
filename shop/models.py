from decimal import Decimal, ROUND_HALF_UP
import re

from django.core.exceptions import ValidationError
from django.core.validators import (
    FileExtensionValidator,
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe
from django.utils.text import slugify


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def split_terms(value):
    """Split a comma / Persian-comma / newline separated string into a clean list."""
    if not value:
        return []
    parts = re.split(r"[,\u060C\n\r]+", value)
    return [p.strip() for p in parts if p.strip()]


# ---------------------------------------------------------------------------
# Reusable catalogs: sizes and colors
# ---------------------------------------------------------------------------

class Size(models.Model):
    name = models.CharField("سایز", max_length=20, unique=True)
    order = models.PositiveSmallIntegerField("ترتیب نمایش", default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "سایز"
        verbose_name_plural = "سایزها"

    def __str__(self):
        return self.name


class Color(models.Model):
    name = models.CharField("نام رنگ", max_length=50, unique=True)
    hex_code = models.CharField(
        "کد رنگ",
        max_length=7,
        blank=True,
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "کد رنگ باید مثل #6B8E23 باشد.")],
        help_text="اختیاری. مثل #6B8E23",
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "رنگ"
        verbose_name_plural = "رنگ‌ها"

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Category (hierarchical: e.g. زنانه > ست ورزشی)
# ---------------------------------------------------------------------------

class Category(models.Model):
    name = models.CharField("نام دسته‌بندی", max_length=120)
    slug = models.SlugField(
        "اسلاگ", max_length=150, unique=True, blank=True, allow_unicode=True,
        help_text="خالی بگذارید تا از روی نام ساخته شود.",
    )
    parent = models.ForeignKey(
        "self", verbose_name="دسته والد", null=True, blank=True,
        on_delete=models.PROTECT, related_name="children",
    )
    description = models.TextField("توضیحات", blank=True)
    image = models.ImageField("تصویر", upload_to="categories/", null=True, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)

    # SEO
    focus_keyword = models.CharField("کلیدواژه کانونی", max_length=120, blank=True)
    seo_title = models.CharField("عنوان سئو", max_length=70, blank=True)
    meta_description = models.CharField("متا دسکریپشن", max_length=320, blank=True)

    created_at = models.DateTimeField("ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "دسته‌بندی"
        verbose_name_plural = "دسته‌بندی‌ها"

    def __str__(self):
        return " › ".join(c.name for c in self.get_path())

    def clean(self):
        node = self.parent
        while node is not None:
            if self.pk and node.pk == self.pk:
                raise ValidationError({"parent": "یک دسته نمی‌تواند والد خودش یا زیرمجموعه‌اش باشد."})
            node = node.parent

    def _generate_unique_slug(self):
        base = (slugify(self.name, allow_unicode=True) or "category")[:140]
        slug, n = base, 2
        qs = Category.objects.exclude(pk=self.pk)
        while qs.filter(slug=slug).exists():
            slug = f"{base}-{n}"
            n += 1
        return slug

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        super().save(*args, **kwargs)

    # --- Tree helpers ----------------------------------------------------
    def get_path(self):
        """Root -> ... -> self (handy for breadcrumbs)."""
        path, node = [], self
        while node is not None:
            path.append(node)
            node = node.parent
        return list(reversed(path))

    def get_descendant_ids(self, include_self=True):
        ids = [self.pk] if include_self else []
        frontier = [self.pk]
        while frontier:
            frontier = list(
                Category.objects.filter(parent_id__in=frontier).values_list("pk", flat=True)
            )
            ids.extend(frontier)
        return ids

    def all_products(self):
        """Active products in this category and all its subcategories."""
        return Product.objects.filter(
            categories__in=self.get_descendant_ids(), is_active=True
        ).distinct()

    @property
    def seo_title_or_name(self):
        return self.seo_title or self.name

    @property
    def meta_description_or_excerpt(self):
        return self.meta_description or (self.description or "")[:160]


# ---------------------------------------------------------------------------
# Product
# ---------------------------------------------------------------------------

class Product(models.Model):
    # --- Required --------------------------------------------------------
    name = models.CharField("نام محصول", max_length=255)
    price = models.DecimalField(
        "قیمت",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )

    # --- Identity --------------------------------------------------------
    slug = models.SlugField(
        "اسلاگ", max_length=255, unique=True, blank=True, allow_unicode=True,
        help_text="خالی بگذارید تا از روی نام محصول ساخته شود.",
    )
    sku = models.CharField(
        "کد محصول (SKU)", max_length=64, unique=True, null=True, blank=True,
    )

    categories = models.ManyToManyField(
        Category, verbose_name="دسته‌بندی‌ها", blank=True, related_name="products",
    )

    # --- Clothing attributes --------------------------------------------
    sizes = models.ManyToManyField(Size, verbose_name="سایزها", blank=True, related_name="products")
    colors = models.ManyToManyField(Color, verbose_name="رنگ‌ها", blank=True, related_name="products")
    piece_count = models.PositiveSmallIntegerField(
        "تعداد تکه", null=True, blank=True, validators=[MinValueValidator(1)],
        help_text="مثلاً ست دو تکه = 2",
    )
    fabric = models.CharField("جنس پارچه", max_length=150, blank=True)
    description = models.TextField(
        "توضیحات (HTML)", blank=True,
        help_text="کد HTML مستقیم ذخیره و هنگام نمایش اجرا می‌شود.",
    )

    # --- Media -----------------------------------------------------------
    featured_image = models.ImageField(
        "تصویر شاخص", upload_to="products/featured/", null=True, blank=True,
    )
    try_on_video = models.FileField(
        "ویدیو تن‌خور", upload_to="products/videos/", null=True, blank=True,
        validators=[FileExtensionValidator(["mp4", "webm", "mov"])],
    )

    # --- Discount / special price ---------------------------------------
    discount_percent = models.PositiveSmallIntegerField(
        "درصد تخفیف", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(99)],
    )
    special_price = models.DecimalField(
        "قیمت ویژه", max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="اگر پر شود، به‌جای درصد تخفیف اعمال می‌شود.",
    )
    sale_starts_at = models.DateTimeField("شروع تخفیف", null=True, blank=True)
    sale_ends_at = models.DateTimeField("پایان تخفیف", null=True, blank=True)

    # --- SEO -------------------------------------------------------------
    focus_keyword = models.CharField("کلیدواژه کانونی", max_length=120, blank=True)
    focus_keyword_synonyms = models.TextField(
        "مترادف‌های کلیدواژه کانونی", blank=True,
        help_text="با ویرگول یا خط جدید جدا کنید.",
    )
    related_keywords = models.TextField(
        "کلمات کلیدی مرتبط", blank=True, help_text="با ویرگول یا خط جدید جدا کنید.",
    )
    related_keywords_synonyms = models.TextField(
        "مترادف کلمات کلیدی مرتبط", blank=True, help_text="با ویرگول یا خط جدید جدا کنید.",
    )
    seo_title = models.CharField("عنوان سئو", max_length=70, blank=True)
    meta_description = models.CharField("متا دسکریپشن", max_length=320, blank=True)

    # --- Housekeeping ----------------------------------------------------
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "محصول"
        verbose_name_plural = "محصولات"

    def __str__(self):
        return self.name

    # --- Validation ------------------------------------------------------
    def clean(self):
        errors = {}
        if self.special_price is not None and self.price is not None and self.special_price >= self.price:
            errors["special_price"] = "قیمت ویژه باید کمتر از قیمت اصلی باشد."
        if self.sale_starts_at and self.sale_ends_at and self.sale_ends_at <= self.sale_starts_at:
            errors["sale_ends_at"] = "پایان تخفیف باید بعد از شروع آن باشد."
        if errors:
            raise ValidationError(errors)

    # --- Save: auto slug + empty SKU -> NULL ------------------------------
    def _generate_unique_slug(self):
        base = slugify(self.name, allow_unicode=True) or "product"
        base = base[:240]
        slug, n = base, 2
        qs = Product.objects.exclude(pk=self.pk)
        while qs.filter(slug=slug).exists():
            slug = f"{base}-{n}"
            n += 1
        return slug

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        if not self.sku:
            self.sku = None  # keep UNIQUE working with many blank SKUs
        super().save(*args, **kwargs)

    # --- Pricing ---------------------------------------------------------
    @property
    def is_sale_active(self):
        """True when a discount/special price exists and we're inside its window."""
        if self.special_price is None and not self.discount_percent:
            return False
        now = timezone.now()
        if self.sale_starts_at and now < self.sale_starts_at:
            return False
        if self.sale_ends_at and now > self.sale_ends_at:
            return False
        return True

    @property
    def final_price(self):
        """Price the customer pays right now."""
        if not self.is_sale_active:
            return self.price
        if self.special_price is not None:
            return self.special_price
        discounted = self.price * (Decimal(100) - self.discount_percent) / Decimal(100)
        return discounted.quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    @property
    def discount_amount(self):
        return self.price - self.final_price

    @property
    def effective_discount_percent(self):
        if not self.is_sale_active or not self.price:
            return 0
        return int((self.discount_amount / self.price * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    # --- Description rendering -------------------------------------------
    @property
    def description_html(self):
        """Description as trusted HTML (rendered, not escaped): {{ product.description_html }}"""
        return mark_safe(self.description or "")

    # --- SEO helpers (fall back to sensible defaults) ---------------------
    @property
    def seo_title_or_name(self):
        return self.seo_title or self.name

    @property
    def meta_description_or_excerpt(self):
        if self.meta_description:
            return self.meta_description
        return strip_tags(self.description or "")[:160]

    @property
    def focus_keyword_synonyms_list(self):
        return split_terms(self.focus_keyword_synonyms)

    @property
    def related_keywords_list(self):
        return split_terms(self.related_keywords)

    @property
    def related_keywords_synonyms_list(self):
        return split_terms(self.related_keywords_synonyms)

    @property
    def meta_keywords(self):
        """All keyword terms joined for <meta name="keywords">."""
        terms = (
            ([self.focus_keyword] if self.focus_keyword else [])
            + self.focus_keyword_synonyms_list
            + self.related_keywords_list
            + self.related_keywords_synonyms_list
        )
        seen, out = set(), []
        for t in terms:
            if t not in seen:
                seen.add(t)
                out.append(t)
        return ", ".join(out)


class ProductImage(models.Model):
    """Gallery image."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="gallery")
    image = models.ImageField("تصویر", upload_to="products/gallery/")
    alt_text = models.CharField("متن جایگزین (alt)", max_length=200, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "تصویر گالری"
        verbose_name_plural = "گالری تصاویر"

    def __str__(self):
        return f"{self.product.name} #{self.pk}"


class SizeChartRow(models.Model):
    """One row of the product's size chart. Every measurement is optional."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="size_chart")
    size = models.CharField("سایز", max_length=20)
    chest = models.CharField("دور سینه", max_length=30, blank=True)
    waist = models.CharField("دور کمر", max_length=30, blank=True)
    hip = models.CharField("دور باسن", max_length=30, blank=True)
    shoulder = models.CharField("عرض شانه", max_length=30, blank=True)
    sleeve = models.CharField("قد آستین", max_length=30, blank=True)
    length = models.CharField("قد", max_length=30, blank=True)
    note = models.CharField("توضیح", max_length=120, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "ردیف جدول سایز"
        verbose_name_plural = "جدول سایزبندی"

    def __str__(self):
        return f"{self.product.name} - {self.size}"