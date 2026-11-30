from decimal import Decimal

from django.conf import settings
from django.db import models

from shop.models import Color, Product, Size

MAX_QUANTITY_PER_LINE = 10


class Cart(models.Model):
    """One cart per visitor (anonymous, tracked via session) or per user."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name="کاربر", null=True, blank=True,
        on_delete=models.CASCADE, related_name="cart",
    )
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین تغییر", auto_now=True)

    class Meta:
        verbose_name = "سبد خرید"
        verbose_name_plural = "سبدهای خرید"

    def __str__(self):
        return f"سبد #{self.pk}" + (f" - {self.user}" if self.user_id else " (مهمان)")

    # --- Queries ---------------------------------------------------------
    def lines(self):
        return self.items.select_related("product", "size", "color").order_by("id")

    @property
    def available_lines(self):
        return [i for i in self.lines() if i.is_available]

    # --- Totals (always computed live from the product's current price) ----
    @property
    def total_quantity(self):
        return sum(i.quantity for i in self.available_lines)

    @property
    def subtotal(self):
        """Sum of regular prices (before discounts)."""
        return sum((i.line_original_total for i in self.available_lines), Decimal("0"))

    @property
    def total(self):
        """What the customer pays (discounts/special prices applied)."""
        return sum((i.line_total for i in self.available_lines), Decimal("0"))

    @property
    def discount_total(self):
        return self.subtotal - self.total

    @property
    def is_empty(self):
        return not self.items.exists()

    # --- Mutations -------------------------------------------------------
    def merge_from(self, other):
        """Move all lines of `other` into this cart (quantities add up), then delete it."""
        if other.pk == self.pk:
            return
        for line in other.items.all():
            self.add(line.product, line.size, line.color, line.quantity, clamp=True)
        other.delete()

    def add(self, product, size=None, color=None, quantity=1, clamp=False):
        item, created = CartItem.objects.get_or_create(
            cart=self, product=product, size=size, color=color,
            defaults={"quantity": 0},
        )
        new_qty = item.quantity + quantity
        if clamp:
            new_qty = min(new_qty, MAX_QUANTITY_PER_LINE)
        item.quantity = new_qty
        item.full_clean()
        item.save()
        return item

    def clear(self):
        self.items.all().delete()


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, verbose_name="محصول", on_delete=models.CASCADE, related_name="+")
    size = models.ForeignKey(Size, verbose_name="سایز", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    color = models.ForeignKey(Color, verbose_name="رنگ", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveSmallIntegerField("تعداد", default=1)
    added_at = models.DateTimeField("زمان افزودن", auto_now_add=True)

    class Meta:
        verbose_name = "آیتم سبد"
        verbose_name_plural = "آیتم‌های سبد"

    def __str__(self):
        return f"{self.product} x{self.quantity}"

    # --- Validation ------------------------------------------------------
    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if not 1 <= self.quantity <= MAX_QUANTITY_PER_LINE:
            errors["quantity"] = f"تعداد باید بین ۱ تا {MAX_QUANTITY_PER_LINE} باشد."
        p = self.product
        # A size/color is mandatory when the product offers any; it must be one of them.
        if p.sizes.exists():
            if self.size_id is None:
                errors["size"] = "انتخاب سایز الزامی است."
            elif not p.sizes.filter(pk=self.size_id).exists():
                errors["size"] = "این سایز برای محصول موجود نیست."
        elif self.size_id is not None:
            errors["size"] = "این محصول سایز ندارد."
        if p.colors.exists():
            if self.color_id is None:
                errors["color"] = "انتخاب رنگ الزامی است."
            elif not p.colors.filter(pk=self.color_id).exists():
                errors["color"] = "این رنگ برای محصول موجود نیست."
        elif self.color_id is not None:
            errors["color"] = "این محصول رنگ ندارد."
        if errors:
            raise ValidationError(errors)

    # --- Pricing ---------------------------------------------------------
    @property
    def is_available(self):
        return self.product.is_active

    @property
    def unit_price(self):
        return self.product.final_price

    @property
    def unit_original_price(self):
        return self.product.price

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    @property
    def line_original_total(self):
        return self.unit_original_price * self.quantity

    @property
    def has_discount(self):
        return self.unit_price < self.unit_original_price


# Connect signal receivers whenever the app is loaded (works even with a default apps.py).
from . import signals  # noqa: E402,F401