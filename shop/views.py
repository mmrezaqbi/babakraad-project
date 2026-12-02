import json
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.shortcuts import get_object_or_404, redirect
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from blog.homepage import related_cards
from cart.models import MAX_QUANTITY_PER_LINE

from .currency import CURRENCIES, SESSION_KEY, get_currency
from .models import Product


@require_POST
def set_currency(request):
    code = request.POST.get("currency")
    if code in CURRENCIES:
        request.session[SESSION_KEY] = code  # validated against the language when read
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        target = "/"
    return redirect(target)


# column attribute -> heading of the size chart
SIZE_CHART_COLUMNS = (
    ("chest", _("Chest")), ("waist", _("Waist")), ("hip", _("Hip")), ("shoulder", _("Shoulder")),
    ("sleeve", _("Sleeve")), ("length", _("Length")), ("note", _("Note")),
)


def _size_chart(product):
    """{'columns': [heading, ...], 'rows': [(size, [cell, ...]), ...]} with only the columns that have data."""
    rows = list(product.size_chart.all())
    used = [(attr, label) for attr, label in SIZE_CHART_COLUMNS if any(getattr(r, attr) for r in rows)]
    return {
        "columns": [label for _attr, label in used],
        "rows": [(r.size, [getattr(r, attr) for attr, _label in used]) for r in rows],
    } if rows else None


def _gallery(product):
    """[(url, alt)] in the active language: featured image first, then the gallery; no duplicates."""
    images, seen = [], set()

    def add(file, alt):
        if file and file.name not in seen:
            seen.add(file.name)
            images.append({"url": file.url, "alt": alt})

    add(product.localized_featured_image, product.localized_name)
    for g in product.gallery.all():
        add(g.localized_image, g.localized_alt)
    return images


def _structured_data(request, product, image_urls, prices, currency, in_stock):
    """schema.org/Product (JSON-LD) so search engines can show price and availability."""
    absolute = lambda path: path if path.startswith("http") else settings.SITE_URL.rstrip("/") + path
    data = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": product.localized_name,
        "description": product.meta_description_or_excerpt,
        "url": absolute(request.path),
    }
    if image_urls:
        data["image"] = [absolute(u) for u in image_urls]
    if product.sku:
        data["sku"] = product.sku
    if prices:
        price, code = prices[1], currency
        if code == "IRT":                    # Toman is not an ISO 4217 code: schema.org wants Rial (1 Toman = 10 Rial)
            price, code = price * 10, "IRR"
        data["offers"] = {
            "@type": "Offer",
            "url": data["url"],
            "price": str(price),
            "priceCurrency": code,
            "availability": "https://schema.org/InStock" if in_stock else "https://schema.org/OutOfStock",
        }
    # "<" is escaped so the text can never close the <script> tag
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.filter(is_active=True).prefetch_related(
            "gallery", "variants", "sizes", "colors", "size_chart", "currency_prices", "categories"),
        slug=slug,
    )
    currency = get_currency(request)
    prices = product.price_in(currency)          # (regular, to pay) or None: no price in this currency
    regular = final = saving = None
    percent = 0
    if prices:
        regular, final = prices
        saving = regular - final
        if saving > 0 and regular:
            percent = int((saving / regular * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    variants = [v for v in product.variants.all()]
    gallery = _gallery(product)
    in_stock = product.in_stock and prices is not None
    category = next(iter(product.categories.all()), None)

    return render(request, "product-details.html", {
        "product": product,
        "category": category,
        "gallery": gallery,
        "regular": regular, "final": final, "saving": saving, "percent": percent,
        "on_sale": prices is not None and saving > 0,
        "has_price": prices is not None,
        "in_stock": in_stock,
        "sizes": list(product.sizes.all()),
        "colors": [(c, c.hex_code) for c in product.colors.all()],
        "stock_data": {          # for the page script: which size/colour combinations can be bought
            "tracked": bool(variants),
            "variants": product.variants_data,
        },
        "max_quantity": MAX_QUANTITY_PER_LINE,
        "size_chart": _size_chart(product),
        "related": related_cards(product, currency),
        "jsonld": _structured_data(request, product, [g["url"] for g in gallery], prices, currency, in_stock),
    })
