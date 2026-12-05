from datetime import datetime, timedelta
from decimal import Decimal
from functools import wraps
from urllib.parse import quote

from django import forms
from django.contrib import messages
from django.contrib.auth import logout, views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import FieldDoesNotExist, PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, RestrictedError, Sum
from django.db.models.fields.files import FieldFile
from django.db.models.functions import TruncDate
from django.forms import inlineformset_factory, modelform_factory
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import localtime
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from orders.models import Channel, Order
from orders.reports import sales_by_channel
from shop.currency import format_money
from shop.models import Product, ProductVariant, Review, auto_variants
from blog.models import Article
from analytics.reports import RANGES, build_report
from localdates.calendars import format_date

from .registry import GROUPS, LABELS, REGISTRY, Resource


# ---------------------------------------------------------------- access
def panel_required(view):
    @wraps(view)
    def wrapper(request, *a, **kw):
        u = request.user
        if not (u.is_authenticated and u.is_staff and u.is_active):
            return redirect(f"{reverse('dashboard:login')}?next={quote(request.get_full_path())}")
        return view(request, *a, **kw)
    return wrapper


def can(user, res, action):
    if res.superuser_only and not user.is_superuser:
        return False
    m = res.model._meta
    return user.has_perm(f"{m.app_label}.{action}_{m.model_name}")


def need(user, res, *actions):
    if not any(can(user, res, a) for a in actions):
        raise PermissionDenied


def page(request, template, **extra):
    nav = []
    for title, icon, keys in GROUPS:
        items = [REGISTRY[k] for k in keys if can(request.user, REGISTRY[k], "view") or can(request.user, REGISTRY[k], "change")]
        if items:
            nav.append({"title": title, "icon": icon, "items": items})
    return render(request, template, {"nav": nav, "can_stats": request.user.has_perm("analytics.view_pageview"),
                                       "can_last_stock": request.user.has_perm("shop.view_product") or request.user.has_perm("shop.change_product"),
                                       **extra})


class StaffAuthForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise ValidationError("این حساب به پنل مدیریت دسترسی ندارد.", code="no_staff")


class PanelLogin(auth_views.LoginView):
    template_name = "dashboard/login.html"
    authentication_form = StaffAuthForm
    redirect_authenticated_user = True

    def get_success_url(self):
        return self.get_redirect_url() or reverse("dashboard:home")


@require_POST
def panel_logout(request):
    logout(request)
    return redirect("dashboard:login")


# ---------------------------------------------------------------- display helpers
def cell(obj, name):
    """(kind, text, raw) for one table cell."""
    try:
        f = obj._meta.get_field(name)
    except FieldDoesNotExist:
        f = None
    if f is not None and getattr(f, "choices", None):
        raw = getattr(obj, name)
        return ("badge", getattr(obj, f"get_{name}_display")(), raw)
    v = getattr(obj, name, None)
    if callable(v):
        v = v()
    if isinstance(v, FieldFile):
        return ("img", v.url, "") if v else ("text", "—", "")
    if isinstance(v, bool):
        return ("bool", "", v)
    if v is None or v == "":
        return ("text", "—", "")
    if isinstance(v, Decimal):
        s = f"{v:,.0f}" if v == v.to_integral() else f"{v:,.3f}".rstrip("0").rstrip(".")
        return ("text", s, "")
    if hasattr(v, "tzinfo") and hasattr(v, "hour"):
        return ("text", format_date(localtime(v), "Y/m/d H:i", "fa"), "")
    return ("text", str(v), "")


def header_for(model, col):
    name, label = col if isinstance(col, tuple) else (col, None)
    if label is None:
        try:
            label = str(model._meta.get_field(name).verbose_name)
        except FieldDoesNotExist:
            label = LABELS.get(name, name)
    return name, label


def get_res(key) -> Resource:
    try:
        return REGISTRY[key]
    except KeyError:
        raise Http404


# ---------------------------------------------------------------- forms
class DateTimeLocal(forms.DateTimeInput):
    input_type = "datetime-local"


class PanelForm(forms.ModelForm):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for name, f in self.fields.items():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "p-check"
            elif isinstance(w, forms.SelectMultiple):
                w.attrs["class"] = "p-input p-multi"
            elif isinstance(w, forms.FileInput):
                w.attrs["class"] = "p-file"
            else:
                w.attrs["class"] = "p-input"
            if isinstance(f, forms.DateTimeField):
                f.widget = DateTimeLocal(attrs={"class": "p-input"}, format="%Y-%m-%dT%H:%M")
                f.input_formats = ["%Y-%m-%dT%H:%M", *f.input_formats]
            if isinstance(f.widget, forms.Textarea):
                f.widget.attrs.setdefault("rows", 4)
            if name in ("head_code", "body_end_code", "description", "description_en", "description_ar", "content", "content_en", "content_ar"):
                f.widget.attrs.update(rows=10, dir="ltr", spellcheck="false")
            if name in ("url", "slug", "sku", "email", "phone", "key", "hex_code", "canonical_url", "accent_color"):
                f.widget.attrs["dir"] = "ltr"


def build_form(res, obj):
    fields = [f for _, fs in res.fieldsets for f in fs]
    base = modelform_factory(res.model, form=PanelForm, fields=fields)
    locked = res.locked(obj) if res.locked else ()

    class Form(base):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            for n in locked:
                if n in self.fields:
                    self.fields[n].disabled = True
            if res.hook:
                res.hook(self)
    return Form


def build_formset(inl):
    kw = {"formset": inl.formset} if inl.formset else {}
    FS = inlineformset_factory(_parent(inl), inl.model, fields=inl.fields, extra=inl.extra, can_delete=True, **kw)

    class Styled(FS):
        def add_fields(self, form, index):
            super().add_fields(form, index)
            for f in form.fields.values():
                w = f.widget
                if isinstance(w, forms.CheckboxInput):
                    w.attrs["class"] = "p-check"
                elif isinstance(w, forms.FileInput):
                    w.attrs["class"] = "p-file"
                elif not isinstance(w, forms.HiddenInput):
                    w.attrs["class"] = "p-input"
    return Styled


def _parent(inl):
    """The model on the other side of the inline's single FK to the parent (resolved lazily by registry order)."""
    from .registry import RESOURCES
    for r in RESOURCES:
        if inl in r.inlines:
            return r.model
    raise LookupError(inl)


# ---------------------------------------------------------------- views
@panel_required
def home(request):
    now = timezone.now()
    since = now - timedelta(days=30)
    live = Order.objects.exclude(status__in=Order.EXCLUDED_FROM_REVENUE)
    revenue = [{"text": format_money(r["total"], r["currency"], "fa"), "n": r["n"]}
               for r in live.filter(payment_status="paid", created_at__gte=since)
               .values("currency").annotate(total=Sum("total"), n=Count("id")).order_by("currency")]
    today = timezone.localdate()
    counts = {r["d"]: r["n"] for r in live.filter(created_at__date__gte=today - timedelta(days=13))
              .annotate(d=TruncDate("created_at")).values("d").annotate(n=Count("id"))}
    days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    peak = max([counts.get(d, 0) for d in days] + [1])
    chart = [{"label": format_date(d, "m/d", "fa"), "n": counts.get(d, 0), "h": round(counts.get(d, 0) / peak * 100)} for d in days]
    names = dict(Channel.choices)
    channels = [{"name": names.get(r["channel"], r["channel"] or "نامشخص"), "orders": r["orders"],
                 "revenue": format_money(r["revenue"], r["currency"], "fa")}
                for r in sales_by_channel(start=since.date())]
    tiles = [
        ("bi-hourglass-split", "سفارش در انتظار", Order.objects.filter(status="pending").count(), "orders"),
        ("bi-bag-heart", "محصول فعال", Product.objects.filter(is_active=True).count(), "products"),
        ("bi-journal-richtext", "مقالهٔ منتشرشده", Article.objects.published().count(), "articles"),
        ("bi-exclamation-triangle", "ترکیب کم‌موجودی", ProductVariant.objects.filter(is_active=True, stock__lte=3).count(), "products"),
        ("bi-chat-square-heart", "نظر در انتظار تایید", Review.objects.filter(status=Review.Status.PENDING).count(), "reviews"),
    ]
    return page(request, "dashboard/home.html", tiles=tiles, revenue=revenue, chart=chart, channels=channels,
                low=ProductVariant.objects.filter(is_active=True, stock__lte=3).select_related("product", "size", "color")[:8],
                recent=Order.objects.select_related("source")[:8])


@panel_required
def stats(request):
    """Site visit report (page views, visitors, pages, sources, devices) in the Jalali calendar."""
    if not request.user.has_perm("analytics.view_pageview"):
        raise PermissionDenied
    try:
        days = int(request.GET.get("days", 30))
    except ValueError:
        days = 30
    if days not in {d for d, _ in RANGES}:
        days = 30
    report = build_report(days)
    for s in report["series"]:
        s["label"] = format_date(s["day"], "j F", "fa")
        s["short"] = format_date(s["day"], "j", "fa")
    report["start_text"] = format_date(report["start"], "j F Y", "fa")
    report["end_text"] = format_date(report["end"], "j F Y", "fa")
    return page(request, "dashboard/stats.html", report=report, ranges=RANGES, days=days,
                label_every=max(1, len(report["series"]) // 14))


# ---------------------------------------------------------------- last-stock products
def _int_param(value, default, low, high):
    try:
        return min(max(int(value), low), high)
    except (TypeError, ValueError):
        return default


def last_stock_products(max_sizes=2, max_stock=1):
    """
    Active products that are nearly sold out: at most `max_sizes` sizes still in stock, and every size that is
    in stock has at most `max_stock` units (units of the same size are added up across colours).
    Returns a list of dicts, fewest remaining sizes first.
    """
    per_size = {}  # product_id -> {size_id: [label, units]}
    rows = (ProductVariant.objects.filter(is_active=True, stock__gt=0, product__is_active=True)
            .select_related("size", "color"))
    for v in rows:
        entry = per_size.setdefault(v.product_id, {}).setdefault(v.size_id, [str(v.size) if v.size_id else "بدون سایز", 0])
        entry[1] += v.stock
    eligible = {pid: sizes for pid, sizes in per_size.items()
                if 1 <= len(sizes) <= max_sizes and all(units <= max_stock for _label, units in sizes.values())}
    products = Product.objects.filter(pk__in=eligible).order_by("name")
    result = []
    for p in products:
        sizes = eligible[p.pk]
        result.append({
            "product": p,
            "sizes": [{"label": label, "units": units} for label, units in sizes.values()],
            "size_count": len(sizes),
            "units": sum(units for _label, units in sizes.values()),
        })
    result.sort(key=lambda r: (r["size_count"], r["units"], r["product"].name))
    return result


def _parse_local_dt(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return timezone.make_aware(datetime.strptime(value, "%Y-%m-%dT%H:%M"))
    except ValueError:
        return None


@panel_required
def last_stock(request):
    """Nearly sold-out products (few sizes left, 1 unit each) with a bulk discount form."""
    pres = REGISTRY["products"]
    need(request.user, pres, "view", "change")
    can_change = can(request.user, pres, "change")
    src = request.POST if request.method == "POST" else request.GET
    max_sizes = _int_param(src.get("max_sizes"), 2, 1, 20)
    max_stock = _int_param(src.get("max_stock"), 1, 1, 50)
    here = f"{reverse('dashboard:last_stock')}?max_sizes={max_sizes}&max_stock={max_stock}"

    if request.method == "POST":
        if not can_change:
            raise PermissionDenied
        allowed = {r["product"].pk for r in last_stock_products(max_sizes, max_stock)}
        ids = {int(i) for i in request.POST.getlist("ids") if i.isdigit()} & allowed
        action = request.POST.get("action")
        if not ids:
            messages.error(request, "هیچ محصولی انتخاب نشده است.")
        elif action == "remove":
            n = Product.objects.filter(pk__in=ids).update(
                discount_percent=None, special_price=None, sale_starts_at=None, sale_ends_at=None)
            messages.success(request, f"تخفیف {n} محصول برداشته شد.")
        elif action == "apply":
            percent = _int_param(request.POST.get("percent"), 0, 0, 99)
            starts, ends = _parse_local_dt(request.POST.get("starts")), _parse_local_dt(request.POST.get("ends"))
            if percent < 1:
                messages.error(request, "درصد تخفیف را بین ۱ تا ۹۹ وارد کنید.")
            elif starts and ends and ends <= starts:
                messages.error(request, "پایان تخفیف باید بعد از شروع آن باشد.")
            else:
                # a special price would override the percentage, so it is cleared on these products
                n = Product.objects.filter(pk__in=ids).update(
                    discount_percent=percent, special_price=None, sale_starts_at=starts, sale_ends_at=ends)
                messages.success(request, f"تخفیف {percent}٪ روی {n} محصول اعمال شد.")
        return redirect(here)

    items = last_stock_products(max_sizes, max_stock)
    for r in items:
        p = r["product"]
        r["on_sale"] = p.is_sale_active
        r["percent"] = p.effective_discount_percent if p.is_sale_active else 0
    return page(request, "dashboard/last_stock.html", items=items, max_sizes=max_sizes, max_stock=max_stock,
                can_change=can_change)


@panel_required
def resource_list(request, key):
    res = get_res(key)
    need(request.user, res, "view", "change")
    if res.singleton:
        return redirect("dashboard:edit", key=key, pk=res.model.load().pk)
    qs = res.queryset()
    q = request.GET.get("q", "").strip()
    if q and res.search:
        cond = Q()
        for f in res.search:
            cond |= Q(**{f"{f}__icontains": q})
        qs = qs.filter(cond)
    filters = []
    for name in res.filters:
        f = res.model._meta.get_field(name)
        val = request.GET.get(f"f_{name}", "")
        if f.choices:
            opts = [(str(k), v) for k, v in f.choices]
        elif f.get_internal_type() == "BooleanField":
            opts = [("1", "بله"), ("0", "خیر")]
        else:
            opts = [(str(o.pk), str(o)) for o in f.related_model.objects.all()[:200]]
        if val:
            qs = qs.filter(**{name: (val == "1") if f.get_internal_type() == "BooleanField" else val})
        filters.append({"name": f"f_{name}", "label": str(f.verbose_name), "val": val, "opts": opts})
    qs = qs.distinct()
    pg = Paginator(qs, 25).get_page(request.GET.get("page"))
    cols = [header_for(res.model, c) for c in res.columns]
    rows = [{"obj": o, "cells": [cell(o, n) for n, _ in cols],
             "quick": [q for q in res.quick if getattr(o, q[0]) != q[1]]} for o in pg]
    keep = "&".join(f"{k}={quote(v)}" for k, v in request.GET.items() if k != "page" and v)
    return page(request, "dashboard/list.html", res=res, cols=cols, rows=rows, pg=pg, q=q, filters=filters, keep=keep,
                can_add=res.can_add and can(request.user, res, "add"))


@panel_required
def resource_edit(request, key, pk=None):
    res = get_res(key)
    creating = pk is None
    need(request.user, res, "add" if creating else "change")
    if creating:
        if not res.can_add:
            raise Http404
        obj = res.model(**(res.fixed or {}))
    else:
        obj = get_object_or_404(res.queryset(), pk=pk)
    Form = build_form(res, obj)
    posting = request.method == "POST"
    initial = res.initial(request) if (creating and res.initial) else None
    form = Form(request.POST if posting else None, request.FILES if posting else None, instance=obj, initial=initial)
    sets = [{"title": inl.title, "fs": build_formset(inl)(request.POST if posting else None, request.FILES if posting else None,
                                                          instance=form.instance, prefix=f"inl{i}")}
            for i, inl in enumerate(res.inlines)]
    if posting:
        ok = form.is_valid()
        ok_sets = all([s["fs"].is_valid() for s in sets])
        if ok and ok_sets:
            combos = None
            try:
                with transaction.atomic():
                    saved = form.save()
                    for s in sets:
                        s["fs"].instance = saved
                        s["fs"].save()
                    if res.model is Product:
                        # ticked sizes x colours become stock combinations automatically (stock 0)
                        combos = auto_variants(saved, form.cleaned_data.get("sizes", []), form.cleaned_data.get("colors", []),
                                               form.initial.get("sizes", []), form.initial.get("colors", []))
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "ذخیره شد.")
                if combos and combos["kept"]:
                    messages.warning(request, f"{combos['kept']} ترکیب از سایز/رنگ حذف‌شده هنوز موجودی دارد و نگه داشته شد؛ موجودی‌شان را صفر کنید تا حذف شوند.")
                if combos and combos["created"]:
                    messages.info(request, f"{combos['created']} ترکیب جدید رنگ/سایز با موجودی ۰ ساخته شد؛ تعداد هر ترکیب را وارد کنید.")
                    return redirect("dashboard:edit", key=key, pk=saved.pk)
                if res.singleton:
                    return redirect("dashboard:edit", key=key, pk=saved.pk)
                return redirect("dashboard:list", key=key)
        else:
            messages.error(request, "فرم خطا دارد؛ موارد قرمز را اصلاح کنید.")
    sections = [{"title": t, "fields": [form[f] for f in fs]} for t, fs in res.fieldsets]
    info = [{"title": t, "rows": [(header_for(res.model, n)[1], cell(obj, n)) for n in fs]} for t, fs in res.info] if not creating else []
    tables = []
    if not creating:
        for t, rel, cols in res.info_tables:
            rm = getattr(obj, rel).model
            hs = [header_for(rm, c) for c in cols]
            tables.append({"title": t, "heads": [h for _, h in hs],
                           "rows": [[cell(o, n) for n, _ in hs] for o in getattr(obj, rel).all()]})
    return page(request, "dashboard/form.html", res=res, obj=obj, creating=creating, form=form, sections=sections,
                sets=sets, info=info, tables=tables,
                can_delete=res.can_delete and not creating and can(request.user, res, "delete"))


@panel_required
def resource_delete(request, key, pk):
    res = get_res(key)
    need(request.user, res, "delete")
    if not res.can_delete:
        raise Http404
    obj = get_object_or_404(res.queryset(), pk=pk)
    if request.method == "POST":
        try:
            obj.delete()
        except (ProtectedError, RestrictedError):
            messages.error(request, "این مورد جای دیگری استفاده شده و حذف نمی‌شود.")
            return redirect("dashboard:edit", key=key, pk=pk)
        messages.success(request, "حذف شد.")
        return redirect("dashboard:list", key=key)
    return page(request, "dashboard/delete.html", res=res, obj=obj)


@panel_required
@require_POST
def resource_quick(request, key, pk, field, value):
    """One-click status change from the list (e.g. approve / reject a review)."""
    res = get_res(key)
    need(request.user, res, "change")
    if (field, value) not in {(f, v) for f, v, _l, _i in res.quick}:
        raise Http404
    obj = get_object_or_404(res.queryset(), pk=pk)
    setattr(obj, field, value)
    obj.save()
    messages.success(request, "وضعیت تغییر کرد.")
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = reverse("dashboard:list", args=[key])
    return redirect(target)