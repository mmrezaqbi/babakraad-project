from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .currency import CURRENCIES, SESSION_KEY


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
