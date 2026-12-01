from django import template
from django.conf import settings
from django.urls import translate_url

register = template.Library()


@register.simple_tag(takes_context=True)
def abs_url_for_lang(context, lang):
    """آدرس کامل صفحهٔ فعلی به زبان lang، بدون query string."""
    request = context['request']
    return settings.SITE_URL.rstrip('/') + translate_url(request.path, lang)