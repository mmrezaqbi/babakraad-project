import json
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.contrib import messages
from django.db.models import Prefetch
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from urllib.parse import quote
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from blog.homepage import related_cards
from cart.models import MAX_QUANTITY_PER_LINE

from .currency import CURRENCIES, SESSION_KEY, get_currency
from dashboard.models import SiteSettings

from .forms import ReviewForm
from .models import Product, Review, SizeChartRow, rating_summary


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
    """
    One table per garment (sweatshirt, trousers ...), in the order of the garments:
    [{'title': name or '', 'columns': [heading, ...], 'rows': [(size, [cell, ...]), ...]}, ...]
    Each table only has the columns that have data. Rows without a garment form one untitled table first.
    Empty list when the product has no size chart.
    """
    groups = {}  # garment id (None = no garment) -> [garment, [rows]]
    for r in product.size_chart.all():
        groups.setdefault(r.garment_id, [r.garment, []])[1].append(r)
    ordered = sorted(groups.values(), key=lambda g: (g[0] is not None, g[0].order if g[0] else 0, g[0].name if g[0] else ""))
    tables = []
    for garment, rows in ordered:
        used = [(attr, label) for attr, label in SIZE_CHART_COLUMNS if any(getattr(r, attr) for r in rows)]
        tables.append({
            "title": garment.localized_name if garment else "",
            "columns": [label for _attr, label in used],
            "rows": [(r.size, [getattr(r, attr) for attr, _label in used]) for r in rows],
        })
    return tables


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


def _structured_data(request, product, image_urls, prices, currency, in_stock, summary=None, reviews=()):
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
    if product.localized_fabric:
        data["material"] = product.localized_fabric
    if product.package_weight_g:
        data["weight"] = {"@type": "QuantitativeValue", "value": product.package_weight_g, "unitCode": "GRM"}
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
    if summary and summary["count"]:
        data["aggregateRating"] = {
            "@type": "AggregateRating", "ratingValue": str(summary["average"]),
            "reviewCount": summary["count"], "bestRating": "5", "worstRating": "1",
        }
        data["review"] = [{
            "@type": "Review",
            "author": {"@type": "Person", "name": r.name},
            "reviewRating": {"@type": "Rating", "ratingValue": r.rating, "bestRating": "5", "worstRating": "1"},
            **({"name": r.title} if r.title else {}),
            "reviewBody": r.body,
        } for r in reviews[:5]]
    # "<" is escaped so the text can never close the <script> tag
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def _handle_review(request, product):
    """
    Review form of the product page. Returns (form_or_redirect, extra template context).
    Who may review is a site setting: logged-in customers only, or guests too. Every review waits for approval.
    """
    logged_in = request.user.is_authenticated
    login_required = SiteSettings.cached().reviews_login_required
    can_review = logged_in or not login_required
    if logged_in:
        already = product.reviews.filter(user=request.user).exists()
    else:
        already = product.pk in request.session.get("reviewed_products", [])
    here = product.get_absolute_url()
    state = {
        "can_review": can_review,
        "already_reviewed": already,
        "review_login_url": f"{reverse('accounts:login')}?next={quote(here)}%23reviews",
        "reviews_open": False,
    }

    if request.method == "POST":
        if not can_review:
            messages.error(request, _("Please log in to write a review."))
            return redirect(state["review_login_url"]), state
        if already:
            messages.info(request, _("You have already reviewed this product."))
            return redirect(f"{here}#reviews"), state
        form = ReviewForm(request.POST, guest=not logged_in)
        if form.is_valid():
            data = form.cleaned_data
            if not data["website"]:                      # honeypot filled in = a bot: pretend it worked
                user = request.user if logged_in else None
                Review.objects.create(
                    product=product, user=user,
                    name=data["name"] or (user.get_full_name() or user.get_username() if user else ""),
                    email=data["email"] or (user.email if user else ""),
                    rating=data["rating"], title=data["title"].strip(), body=data["body"],
                )
                if not logged_in:
                    request.session["reviewed_products"] = [*request.session.get("reviewed_products", []), product.pk]
            messages.success(request, _("Thank you! Your review will appear after it has been approved."))
            return redirect(f"{here}#reviews"), state
        state["reviews_open"] = True
        return form, state

    return (ReviewForm(guest=not logged_in) if can_review and not already else None), state


def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.filter(is_active=True).prefetch_related(
            "gallery", "variants", "sizes", "colors", "currency_prices", "categories",
            Prefetch("size_chart", queryset=SizeChartRow.objects.select_related("garment"))),
        slug=slug,
    )
    review_form, reviews_state = _handle_review(request, product)
    if isinstance(review_form, HttpResponseRedirect):
        return review_form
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
    reviews = list(product.reviews.filter(status=Review.Status.APPROVED)[:30])
    summary = rating_summary(product)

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
        "size_charts": _size_chart(product),
        "related": related_cards(product, currency),
        "jsonld": _structured_data(request, product, [g["url"] for g in gallery], prices, currency, in_stock,
                                   summary, reviews),
        "reviews": reviews,
        "rating": summary,
        "review_form": review_form,
        **reviews_state,
    })