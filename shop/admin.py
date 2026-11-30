from django.contrib import admin

from .models import Category, Color, Product, ProductImage, Size, SizeChartRow


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


class SizeChartRowInline(admin.TabularInline):
    model = SizeChartRow
    extra = 1


@admin.register(Size)
class SizeAdmin(admin.ModelAdmin):
    list_display = ("name", "order")
    list_editable = ("order",)


@admin.register(Color)
class ColorAdmin(admin.ModelAdmin):
    list_display = ("name", "hex_code")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("__str__", "parent", "order", "is_active")
    list_editable = ("order", "is_active")
    list_filter = ("is_active", "parent")
    search_fields = ("name", "slug", "focus_keyword")
    prepopulated_fields = {"slug": ("name",)}
    fieldsets = (
        ("اطلاعات اصلی", {"fields": ("name", "parent", "description", "image", "order", "is_active")}),
        ("سئو", {"fields": ("slug", "seo_title", "meta_description", "focus_keyword")}),
    )


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "sku", "price", "special_price", "discount_percent", "is_active")
    list_filter = ("is_active", "categories", "sizes", "colors")
    search_fields = ("name", "sku", "slug", "focus_keyword")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("categories", "sizes", "colors")
    inlines = [ProductImageInline, SizeChartRowInline]
    fieldsets = (
        ("اطلاعات اصلی", {"fields": ("name", "price", "is_active")}),
        ("مشخصات پوشاک", {"fields": ("categories", "sizes", "colors", "piece_count", "fabric", "description")}),
        ("تخفیف و قیمت ویژه", {
            "fields": ("discount_percent", "special_price", "sale_starts_at", "sale_ends_at"),
        }),
        ("رسانه", {"fields": ("featured_image", "try_on_video")}),
        ("سئو", {
            "fields": (
                "slug", "sku", "seo_title", "meta_description",
                "focus_keyword", "focus_keyword_synonyms",
                "related_keywords", "related_keywords_synonyms",
            ),
        }),
    )