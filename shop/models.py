from decimal import Decimal, ROUND_HALF_UP
import re

from django.core.exceptions import ValidationError
from django.core.validators import (
    FileExtensionValidator,
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe
from django.utils.text import slugify
from django.utils.translation import get_language

from .currency import BASE_CURRENCY, FOREIGN_CURRENCY_CHOICES, fits_precision, quantize


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def split_terms(value):
    """Split a comma / Persian-comma / newline separated string into a clean list."""
    if not value:
        return []
    parts = re.split(r"[,\u060C\n\r]+", value)
    return [p.strip() for p in parts if p.strip()]


def localized(obj, base, lang=None):
    """
    Text of `base` in the active language. The plain field (`name`, `description`, ...) is the
    Persian original; `<base>_en` / `<base>_ar` hold the translations and an empty translation
    falls back to the Persian text, so a half-translated catalogue never shows blanks.
    """
    lang = (lang or get_language() or "fa")[:2]
    if lang in ("en", "ar"):
        value = getattr(obj, f"{base}_{lang}", "")
        if value:
            return value
    return getattr(obj, base)


def localized_file(obj, base, lang=None):
    """
    Same idea as `localized`, for image / file fields: `<base>_en` / `<base>_ar` hold the version
    made for that language; when it has not been uploaded the default (Persian) file is used.
    Returns the field file (falsy when nothing is uploaded at all).
    """
    lang = (lang or get_language() or "fa")[:2]
    if lang in ("en", "ar"):
        value = getattr(obj, f"{base}_{lang}", None)
        if value:
            return value
    return getattr(obj, base)


# ---------------------------------------------------------------------------
# Reusable catalogs: sizes and colors
# ---------------------------------------------------------------------------

class Size(models.Model):
    name = models.CharField("سایز", max_length=20, unique=True)
    order = models.PositiveSmallIntegerField("ترتیب نمایش", default=0)
    # Translations (empty = the Persian name above is shown)
    name_en = models.CharField("سایز (English)", max_length=20, blank=True)
    name_ar = models.CharField("سایز (العربية)", max_length=20, blank=True)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "سایز"
        verbose_name_plural = "سایزها"

    def __str__(self):
        return self.name

    @property
    def localized_name(self):
        return localized(self, "name")


class Color(models.Model):
    name = models.CharField("نام رنگ", max_length=50, unique=True)
    hex_code = models.CharField(
        "کد رنگ",
        max_length=7,
        blank=True,
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "کد رنگ باید مثل #6B8E23 باشد.")],
        help_text="اختیاری. مثل #6B8E23",
    )
    # Translations (empty = the Persian name above is shown)
    name_en = models.CharField("نام رنگ (English)", max_length=50, blank=True)
    name_ar = models.CharField("نام رنگ (العربية)", max_length=50, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "رنگ"
        verbose_name_plural = "رنگ‌ها"

    def __str__(self):
        return self.name

    @property
    def localized_name(self):
        return localized(self, "name")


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

    # Translations (empty = the Persian text above is shown)
    name_en = models.CharField("نام دسته‌بندی (English)", max_length=120, blank=True)
    name_ar = models.CharField("نام دسته‌بندی (العربية)", max_length=120, blank=True)
    description_en = models.TextField("توضیحات (English)", blank=True)
    description_ar = models.TextField("توضیحات (العربية)", blank=True)
    seo_title_en = models.CharField("عنوان سئو (English)", max_length=70, blank=True)
    seo_title_ar = models.CharField("عنوان سئو (العربية)", max_length=70, blank=True)
    meta_description_en = models.CharField("متا دسکریپشن (English)", max_length=320, blank=True)
    meta_description_ar = models.CharField("متا دسکریپشن (العربية)", max_length=320, blank=True)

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
    def localized_name(self):
        return localized(self, "name")

    @property
    def localized_description(self):
        return localized(self, "description")

    @property
    def seo_title_or_name(self):
        return localized(self, "seo_title") or self.localized_name

    @property
    def meta_description_or_excerpt(self):
        return localized(self, "meta_description") or (self.localized_description or "")[:160]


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
    sizes = models.ManyToManyField(
        Size, verbose_name="سایزها", blank=True, related_name="products",
        help_text="اگر پایین صفحه «ترکیب‌های موجودی» تعریف کنید، این فیلد خودکار از روی آن‌ها تنظیم می‌شود.",
    )
    colors = models.ManyToManyField(
        Color, verbose_name="رنگ‌ها", blank=True, related_name="products",
        help_text="اگر پایین صفحه «ترکیب‌های موجودی» تعریف کنید، این فیلد خودکار از روی آن‌ها تنظیم می‌شود.",
    )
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
    featured_image_en = models.ImageField(
        "تصویر شاخص (English)", upload_to="products/featured/en/", null=True, blank=True,
        help_text="اختیاری. خالی = تصویر شاخص اصلی در نسخهٔ انگلیسی نمایش داده می‌شود.",
    )
    featured_image_ar = models.ImageField(
        "تصویر شاخص (العربية)", upload_to="products/featured/ar/", null=True, blank=True,
        help_text="اختیاری. خالی = تصویر شاخص اصلی در نسخهٔ عربی نمایش داده می‌شود.",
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

    # --- Translations (empty = the Persian text above is shown) ------------
    name_en = models.CharField("نام محصول (English)", max_length=255, blank=True)
    name_ar = models.CharField("نام محصول (العربية)", max_length=255, blank=True)
    description_en = models.TextField("توضیحات HTML (English)", blank=True)
    description_ar = models.TextField("توضیحات HTML (العربية)", blank=True)
    fabric_en = models.CharField("جنس پارچه (English)", max_length=150, blank=True)
    fabric_ar = models.CharField("جنس پارچه (العربية)", max_length=150, blank=True)
    seo_title_en = models.CharField("عنوان سئو (English)", max_length=70, blank=True)
    seo_title_ar = models.CharField("عنوان سئو (العربية)", max_length=70, blank=True)
    meta_description_en = models.CharField("متا دسکریپشن (English)", max_length=320, blank=True)
    meta_description_ar = models.CharField("متا دسکریپشن (العربية)", max_length=320, blank=True)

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

    def get_absolute_url(self):
        """Product page in the active language: /<lang>/product/<slug>/"""
        return reverse("shop:product", kwargs={"slug": self.slug})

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

    # --- Stock (per size/colour variant) -----------------------------------
    @property
    def has_variants(self):
        return self.variants.exists()

    @property
    def total_stock(self):
        """Units available across active variants; None when stock isn't tracked."""
        if not self.has_variants:
            return None
        return sum(v.stock for v in self.variants.filter(is_active=True))

    @property
    def in_stock(self):
        stock = self.total_stock
        return True if stock is None else stock > 0

    @property
    def variants_data(self):
        """Plain list for templates/JS: [{'size': id, 'color': id, 'stock': n}, ...]."""
        return [
            {"size": v.size_id, "color": v.color_id, "stock": v.stock if v.is_active else 0}
            for v in self.variants.all()
        ]

    def generate_variants(self, initial_stock=0):
        """Create every missing size x colour combination (stock 0). Returns how many were created."""
        sizes = list(self.sizes.all()) or [None]
        colors = list(self.colors.all()) or [None]
        if sizes == [None] and colors == [None]:
            return 0
        created = 0
        with transaction.atomic():
            for size in sizes:
                for color in colors:
                    _, was_created = ProductVariant.objects.get_or_create(
                        product=self, size=size, color=color, defaults={"stock": initial_stock})
                    created += was_created
        return created

    # --- Pricing ---------------------------------------------------------
    @property
    def is_sale_active(self):
        """True when a discount/special price exists and we're inside its window."""
        if self.special_price is None and not self.discount_percent:
            return False
        return self.in_sale_window

    @property
    def in_sale_window(self):
        """True when now is between the (optional) start and end of the sale."""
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

    # --- Prices per currency ---------------------------------------------
    def price_in(self, currency):
        """
        (regular price, price to pay) in `currency`, or None when the product has no price
        in it. The discount percent and sale window apply to every currency; a special
        price is entered separately for each one.
        """
        if currency == BASE_CURRENCY:
            return self.price, self.final_price
        row = next((r for r in self.currency_prices.all() if r.currency == currency), None)
        if row is None:
            return None
        final = row.price
        if self.in_sale_window:
            if row.special_price is not None:
                final = row.special_price
            elif self.discount_percent:
                final = quantize(row.price * (Decimal(100) - self.discount_percent) / Decimal(100), currency)
        return row.price, final

    # --- Description rendering -------------------------------------------
    @property
    def description_html(self):
        """Description (in the active language) as trusted HTML: {{ product.description_html }}"""
        return mark_safe(self.localized_description or "")

    # --- Text in the active language (see `localized`) ---------------------
    @property
    def localized_name(self):
        return localized(self, "name")

    @property
    def localized_description(self):
        return localized(self, "description")

    @property
    def localized_fabric(self):
        return localized(self, "fabric")

    # --- Images in the active language (see `localized_file`) --------------
    @property
    def localized_featured_image(self):
        return localized_file(self, "featured_image")

    @property
    def display_image(self):
        """Featured image in the active language, else the first gallery image; None when there is none."""
        if self.localized_featured_image:
            return self.localized_featured_image
        for g in self.gallery.all():          # uses prefetch_related("gallery") when present
            image = g.localized_image
            if image:
                return image
        return None

    # --- SEO helpers (fall back to sensible defaults) ---------------------
    @property
    def seo_title_or_name(self):
        return localized(self, "seo_title") or self.localized_name

    @property
    def meta_description_or_excerpt(self):
        description = localized(self, "meta_description")
        if description:
            return description
        return strip_tags(self.localized_description or "")[:160]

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


class ProductPrice(models.Model):
    """Hand-entered price of a product in a currency other than Toman."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="currency_prices")
    currency = models.CharField("ارز", max_length=3, choices=FOREIGN_CURRENCY_CHOICES)
    price = models.DecimalField(
        "قیمت", max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal("0"))],
    )
    special_price = models.DecimalField(
        "قیمت ویژه", max_digits=12, decimal_places=3, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        ordering = ["currency"]
        verbose_name = "قیمت ارزی"
        verbose_name_plural = "قیمت‌های ارزی"
        constraints = [
            models.UniqueConstraint(fields=["product", "currency"], name="uniq_price_per_currency"),
        ]

    def __str__(self):
        return f"{self.product.name} - {self.currency}"

    def clean(self):
        errors = {}
        if self.currency in dict(FOREIGN_CURRENCY_CHOICES):
            for field in ("price", "special_price"):
                value = getattr(self, field)
                if value is not None and not fits_precision(value, self.currency):
                    errors[field] = "تعداد رقم اعشار برای این ارز بیش از حد مجاز است."
        if self.price is not None and self.special_price is not None and self.special_price >= self.price:
            errors["special_price"] = "قیمت ویژه باید کمتر از قیمت اصلی باشد."
        if errors:
            raise ValidationError(errors)


class ProductImage(models.Model):
    """Gallery image."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="gallery")
    image = models.ImageField("تصویر", upload_to="products/gallery/")
    alt_text = models.CharField("متن جایگزین (alt)", max_length=200, blank=True)
    image_en = models.ImageField("تصویر (English)", upload_to="products/gallery/en/", null=True, blank=True)
    image_ar = models.ImageField("تصویر (العربية)", upload_to="products/gallery/ar/", null=True, blank=True)
    alt_text_en = models.CharField("متن جایگزین (English)", max_length=200, blank=True)
    alt_text_ar = models.CharField("متن جایگزین (العربية)", max_length=200, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "تصویر گالری"
        verbose_name_plural = "گالری تصاویر"

    def __str__(self):
        return f"{self.product.name} #{self.pk}"

    @property
    def localized_image(self):
        return localized_file(self, "image")

    @property
    def localized_alt(self):
        return localized(self, "alt_text") or self.product.localized_name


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


class ProductVariant(models.Model):
    """One sellable combination (e.g. black / S) with its own stock."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    size = models.ForeignKey(Size, verbose_name="سایز", null=True, blank=True, on_delete=models.PROTECT, related_name="variants")
    color = models.ForeignKey(Color, verbose_name="رنگ", null=True, blank=True, on_delete=models.PROTECT, related_name="variants")
    stock = models.PositiveIntegerField("موجودی", default=0)
    sku = models.CharField("SKU ترکیب", max_length=64, unique=True, null=True, blank=True)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "ترکیب موجودی"
        verbose_name_plural = "ترکیب‌های موجودی (رنگ / سایز)"
        ordering = ["size__order", "size__name", "color__name"]
        constraints = [
            models.UniqueConstraint(fields=["product", "size", "color"], name="uniq_variant_size_color",
                                    condition=Q(size__isnull=False, color__isnull=False)),
            models.UniqueConstraint(fields=["product", "size"], name="uniq_variant_size_only",
                                    condition=Q(size__isnull=False, color__isnull=True)),
            models.UniqueConstraint(fields=["product", "color"], name="uniq_variant_color_only",
                                    condition=Q(size__isnull=True, color__isnull=False)),
            models.UniqueConstraint(fields=["product"], name="uniq_variant_plain",
                                    condition=Q(size__isnull=True, color__isnull=True)),
        ]

    def __str__(self):
        parts = [str(x) for x in (self.color, self.size) if x]
        return f"{self.product.name} - {' / '.join(parts) or 'بدون سایز و رنگ'}"

    def clean(self):
        if self.product_id:
            dup = ProductVariant.objects.filter(
                product_id=self.product_id, size_id=self.size_id, color_id=self.color_id,
            ).exclude(pk=self.pk)
            if dup.exists():
                raise ValidationError("این ترکیب سایز و رنگ قبلاً برای این محصول ثبت شده است.")

    def save(self, *args, **kwargs):
        if not self.sku:
            self.sku = None
        super().save(*args, **kwargs)


def sync_product_options(product):
    """Variants are the source of truth: keep Product.sizes / Product.colors in line with them."""
    variants = product.variants.all()
    if not variants.exists():
        return
    product.sizes.set(Size.objects.filter(variants__product=product).distinct())
    product.colors.set(Color.objects.filter(variants__product=product).distinct())


from django.db.models.signals import post_delete, post_save  # noqa: E402
from django.dispatch import receiver  # noqa: E402


@receiver([post_save, post_delete], sender=ProductVariant)
def _sync_options(sender, instance, **kwargs):
    if Product.objects.filter(pk=instance.product_id).exists():
        sync_product_options(instance.product)