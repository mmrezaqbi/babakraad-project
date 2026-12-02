"""Editable site structure: brand, header menu, footer, social links, announcements."""
from django.core.cache import cache
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.urls import NoReverseMatch, reverse
from django.utils.translation import get_language

LANGS = ("fa", "en", "ar")
LANG_LABELS = {"fa": "فارسی", "en": "English", "ar": "العربية"}


def pick(obj, base, lang=None):
    """Value of base_<lang>, falling back to the other languages when it is empty."""
    lang = (lang or get_language() or "fa")[:2]
    for code in (lang, "fa", "en", "ar"):
        value = getattr(obj, f"{base}_{code}", "")
        if value:
            return value
    return ""


def i18n(base):
    return property(lambda self: pick(self, base))


def trio(label, field=models.CharField, **kw):
    """Three fields (fa / en / ar) for one piece of text."""
    kw.setdefault("blank", True)
    if field is models.CharField:
        kw.setdefault("max_length", 200)
    return tuple(field(f"{label} ({LANG_LABELS[c]})", **kw) for c in LANGS)


class SiteSettings(models.Model):
    """Single row (pk=1) with everything global about the site."""
    # Brand
    site_name_fa, site_name_en, site_name_ar = trio("نام سایت", max_length=120)
    tagline_fa, tagline_en, tagline_ar = trio("شعار", max_length=200)
    logo = models.ImageField("لوگو", upload_to="site/", null=True, blank=True)
    show_logo_text = models.BooleanField("نمایش نام سایت کنار لوگو", default=True)
    logo_height = models.PositiveSmallIntegerField("ارتفاع لوگو (پیکسل)", default=44)
    favicon = models.ImageField("فاویکون", upload_to="site/", null=True, blank=True)
    accent_color = models.CharField("رنگ اصلی سایت", max_length=7, blank=True,
                                    help_text="مثل #C9A45C. خالی = رنگ پیش‌فرض قالب")

    # SEO defaults
    default_meta_description_fa, default_meta_description_en, default_meta_description_ar = trio(
        "توضیح متای پیش‌فرض", field=models.TextField)
    og_image = models.ImageField("تصویر پیش‌فرض اشتراک‌گذاری", upload_to="site/", null=True, blank=True)
    head_code = models.TextField("کد داخل <head>", blank=True,
                                 help_text="مثلاً Google Analytics یا تأیید مالکیت. HTML خام و بدون فیلتر.")
    body_end_code = models.TextField("کد انتهای <body>", blank=True, help_text="HTML خام و بدون فیلتر.")

    # Contact
    phone = models.CharField("تلفن", max_length=40, blank=True)
    email = models.EmailField("ایمیل", blank=True)
    address_fa, address_en, address_ar = trio("آدرس", max_length=255)
    working_hours_fa, working_hours_en, working_hours_ar = trio(
        "ساعات کاری", field=models.TextField, help_text="هر خط یک سطر")

    # Header
    topbar_enabled = models.BooleanField("نمایش نوار بالای هدر", default=True)
    topbar_help_text_fa, topbar_help_text_en, topbar_help_text_ar = trio("متن کنار تلفن (نوار بالا)", max_length=100)
    show_search = models.BooleanField("نمایش جست‌وجو در هدر", default=True)
    show_currency_switcher = models.BooleanField("نمایش انتخاب ارز", default=True)
    show_language_switcher = models.BooleanField("نمایش انتخاب زبان", default=True)

    # Footer
    footer_about_fa, footer_about_en, footer_about_ar = trio("متن درباره ما در فوتر", field=models.TextField)
    copyright_fa, copyright_en, copyright_ar = trio("متن کپی‌رایت", max_length=200)
    show_template_credit = models.BooleanField(
        "نمایش لینک سازندهٔ قالب", default=True,
        help_text="لایسنس BootstrapMade فقط با خرید نسخهٔ Pro اجازهٔ حذف این لینک را می‌دهد.")

    # Reviews
    reviews_login_required = models.BooleanField(
        "ثبت نظر و امتیاز فقط برای کاربران واردشده", default=True,
        help_text="روشن: فقط کاربرانی که وارد حساب خود شده‌اند می‌توانند نظر بدهند. "
                  "خاموش: کاربر مهمان هم می‌تواند با نوشتن نام خود نظر بدهد. "
                  "در هر دو حالت نظرها بعد از تایید شما نمایش داده می‌شوند.")

    # Maintenance
    maintenance_mode = models.BooleanField("حالت تعمیر و نگهداری", default=False,
                                           help_text="فقط کاربران staff سایت را می‌بینند.")
    maintenance_message_fa, maintenance_message_en, maintenance_message_ar = trio(
        "پیام صفحهٔ تعمیر", field=models.TextField)

    class Meta:
        verbose_name = "تنظیمات سایت"
        verbose_name_plural = "تنظیمات سایت"

    def __str__(self):
        return self.site_name or "تنظیمات سایت"

    site_name = i18n("site_name")
    tagline = i18n("tagline")
    default_meta_description = i18n("default_meta_description")
    address = i18n("address")
    working_hours = i18n("working_hours")
    topbar_help_text = i18n("topbar_help_text")
    footer_about = i18n("footer_about")
    copyright_text = i18n("copyright")
    maintenance_message = i18n("maintenance_message")

    @property
    def working_hours_lines(self):
        return [l for l in self.working_hours.splitlines() if l.strip()]

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={
            "site_name_fa": "بابک راد", "site_name_en": "Babak Raad", "site_name_ar": "بابک راد"})
        return obj

    @classmethod
    def cached(cls):
        obj = cache.get("dash_settings")
        if obj is None:
            obj = cls.load()
            cache.set("dash_settings", obj, 300)
        return obj


class FooterColumn(models.Model):
    title_fa, title_en, title_ar = trio("عنوان ستون", max_length=100)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "ستون فوتر"
        verbose_name_plural = "ستون‌های فوتر"

    title = i18n("title")

    def __str__(self):
        return self.title or f"ستون #{self.pk}"

    def clean(self):
        if not (self.title_fa or self.title_en or self.title_ar):
            from django.core.exceptions import ValidationError
            raise ValidationError({"title_fa": "حداقل یک عنوان لازم است."})


class MenuItem(models.Model):
    class Place(models.TextChoices):
        HEADER = "header", "منوی اصلی هدر"
        FOOTER = "footer", "لینک ستون فوتر"
        LEGAL = "legal", "لینک‌های پایین فوتر"

    place = models.CharField("جایگاه", max_length=10, choices=Place.choices, default=Place.HEADER)
    column = models.ForeignKey(FooterColumn, verbose_name="ستون فوتر", null=True, blank=True,
                               on_delete=models.CASCADE, related_name="items")
    parent = models.ForeignKey("self", verbose_name="زیرمنوی", null=True, blank=True,
                               on_delete=models.CASCADE, related_name="children")
    title_fa, title_en, title_ar = trio("عنوان", max_length=100)
    url = models.CharField("آدرس", max_length=300, blank=True,
                           help_text="آدرس کامل، مسیر مثل /fa/cart/، یا نام URL مثل cart:detail")
    new_tab = models.BooleanField("باز شدن در تب جدید", default=False)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "آیتم منو"
        verbose_name_plural = "آیتم‌های منو"

    title = i18n("title")

    def __str__(self):
        return self.title or f"آیتم #{self.pk}"

    @property
    def resolved_url(self):
        u = (self.url or "").strip()
        if not u:
            return "#"
        if u.startswith(("http://", "https://", "/", "#", "tel:", "mailto:")):
            return u
        try:
            return reverse(u)
        except NoReverseMatch:
            return u

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if not (self.title_fa or self.title_en or self.title_ar):
            errors["title_fa"] = "حداقل یک عنوان لازم است."
        if self.place == self.Place.FOOTER and not self.column_id:
            errors["column"] = "ستون فوتر را انتخاب کنید."
        if self.place != self.Place.FOOTER:
            self.column = None
        if self.parent_id:
            if self.place != self.Place.HEADER:
                errors["parent"] = "زیرمنو فقط برای هدر مجاز است."
            elif self.parent_id == self.pk or self.parent.parent_id:
                errors["parent"] = "فقط یک سطح زیرمنو مجاز است."
        if errors:
            raise ValidationError(errors)


class SocialLink(models.Model):
    PLATFORMS = [
        ("instagram", "اینستاگرام", "bi-instagram"), ("telegram", "تلگرام", "bi-telegram"),
        ("whatsapp", "واتساپ", "bi-whatsapp"), ("facebook", "فیسبوک", "bi-facebook"),
        ("x", "X (توییتر)", "bi-twitter-x"), ("youtube", "یوتیوب", "bi-youtube"),
        ("tiktok", "تیک‌تاک", "bi-tiktok"), ("pinterest", "پینترست", "bi-pinterest"),
        ("linkedin", "لینکدین", "bi-linkedin"), ("snapchat", "اسنپ‌چت", "bi-snapchat"),
        ("other", "سایر", "bi-link-45deg"),
    ]
    platform = models.CharField("پلتفرم", max_length=20, choices=[(k, n) for k, n, _ in PLATFORMS])
    url = models.URLField("آدرس")
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "شبکهٔ اجتماعی"
        verbose_name_plural = "شبکه‌های اجتماعی"

    def __str__(self):
        return self.get_platform_display()

    @property
    def icon(self):
        return {k: i for k, _, i in self.PLATFORMS}.get(self.platform, "bi-link-45deg")


class Announcement(models.Model):
    text_fa, text_en, text_ar = trio("متن اعلان", max_length=200)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "اعلان نوار بالا"
        verbose_name_plural = "اعلان‌های نوار بالا"

    text = i18n("text")

    def __str__(self):
        return self.text or f"اعلان #{self.pk}"


@receiver([post_save, post_delete], sender=SiteSettings)
@receiver([post_save, post_delete], sender=FooterColumn)
@receiver([post_save, post_delete], sender=MenuItem)
@receiver([post_save, post_delete], sender=SocialLink)
@receiver([post_save, post_delete], sender=Announcement)
def _clear_site_cache(sender, **kwargs):
    cache.delete_many(["dash_settings"] + [f"dash_ctx:{c}" for c in LANGS])
