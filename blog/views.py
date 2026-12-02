from django.shortcuts import render

from shop.currency import get_currency

from .homepage import build_home


def homePage(request):
    return render(request, 'index.html', build_home(get_currency(request)))
