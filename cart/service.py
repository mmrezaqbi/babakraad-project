"""Request <-> Cart glue. The cart id lives in the session, which survives login."""
from .models import Cart

SESSION_KEY = "cart_id"


def get_cart(request, create=False):
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        if create:
            cart, _ = Cart.objects.get_or_create(user=user)
            return cart
        return Cart.objects.filter(user=user).first()

    cart_id = request.session.get(SESSION_KEY)
    cart = Cart.objects.filter(pk=cart_id, user__isnull=True).first() if cart_id else None
    if cart is None and create:
        cart = Cart.objects.create()
        request.session[SESSION_KEY] = cart.pk
    return cart