# نصب پنل مدیریت (اپ dashboard)

## ۱) فایل‌ها را در ریشهٔ پروژه کپی کنید
- پوشهٔ `dashboard/` کنار `shop/`, `blog/`, ...
- `templates/partials/header.html` و `footer.html` را جایگزین فایل‌های فعلی کنید.

## ۲) config/settings.py
```python
INSTALLED_APPS += ['dashboard.apps.DashboardConfig']

# MIDDLEWARE: بعد از AuthenticationMiddleware
'dashboard.middleware.MaintenanceMiddleware',

# TEMPLATES -> context_processors: اضافه کنید
'dashboard.context_processors.site',
```

## ۳) config/urls.py
داخل `urlpatterns` (بیرون از i18n_patterns):
```python
path('panel/', include('dashboard.urls')),
```
و در `robots_txt` خط `"Disallow: /panel/",` را کنار `/admin/` اضافه کنید.

## ۴) templates/base.html — چهار تغییر کوچک
1. `<title>`: `{% block title %}{{ site.site_name }}{% endblock %}`
2. توضیح متا: `{% block meta_description %}{{ site.default_meta_description }}{% endblock %}`
3. فاویکون: `<link href="{% if site.favicon %}{{ site.favicon.url }}{% else %}{% static 'img/favicon.png' %}{% endif %}" rel="icon">`
4. بعد از `{% block extra_css %}{% endblock %}`:
```django
{% if site.accent_color %}<style>:root{--accent-color:{{ site.accent_color }}}</style>{% endif %}
{{ site.head_code|safe }}
```
و درست قبل از `</body>`: `{{ site.body_end_code|safe }}`

## ۵) اجرا
```bash
python manage.py makemigrations dashboard
python manage.py migrate
python manage.py seed_panel      # منو/فوتر/اعلان اولیه (فقط روی جدول خالی)
python manage.py runserver
```
آدرس پنل: `/panel/` (کاربر باید `is_staff` باشد؛ دسترسی هر بخش از مجوزهای Django می‌آید).

## نکته‌ها
- پنل جنگو (`/admin/`) دست‌نخورده می‌ماند.
- لینک‌های فوتر و شبکه‌های اجتماعی seed با وضعیت «غیرفعال» ساخته می‌شوند؛ آدرس واقعی را بگذارید و فعال کنید.
- رنگ اصلی سایت فرض می‌کند main.css از متغیر `--accent-color` استفاده می‌کند (قالب NiceShop).
- ساعت‌ها در پنل بر اساس TIME_ZONE پروژه (الان UTC) نمایش داده می‌شود.
- سفارش‌ها در پنل فقط وضعیت/پرداخت را تغییر می‌دهند؛ ثبت دستی سفارش همچنان در `/admin/` است.
