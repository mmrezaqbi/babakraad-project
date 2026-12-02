from django.urls import path

from . import views

app_name = "shop"

urlpatterns = [
    # str (not slug): product slugs may be Persian / Arabic (allow_unicode)
    path("product/<str:slug>/", views.product_detail, name="product"),
]
