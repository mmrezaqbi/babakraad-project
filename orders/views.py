from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from cart.service import get_cart

from .forms import CheckoutForm
from .models import Order
from .services import OrderError, create_order


def checkout(request):
    cart = get_cart(request)
    if cart is not None and any(l.product.is_active and not l.has_price for l in cart.lines()):
        messages.error(request, "بعضی کالاها در ارز انتخابی قیمت ندارند.")
        return redirect("cart:detail")
    if cart is None or not cart.available_lines:
        messages.error(request, "سبد خرید شما خالی است.")
        return redirect("cart:detail")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if request.POST.get("currency", cart.currency) != cart.currency:
            messages.error(request, "ارز سفارش تغییر کرده است. مبلغ جدید را بررسی و دوباره ثبت کنید.")
        elif form.is_valid():
            try:
                order = create_order(cart, form.cleaned_data, request)
            except OrderError as exc:
                messages.error(request, str(exc))
                return redirect("cart:detail")
            return redirect("orders:confirmation", token=order.token)
    else:
        form = CheckoutForm()
    return render(request, "checkout.html", {"form": form, "cart": cart, "cart_lines": cart.lines()})


def confirmation(request, token):
    """The unguessable token in the URL is what authorises guests to see their order."""
    order = get_object_or_404(Order.objects.prefetch_related("items"), token=token)
    return render(request, "order-confirmation.html", {"order": order})