from django.urls import path
from .views import about_page, homePage, site_page

urlpatterns = [
    path('' , homePage , name="home"),
    path('about/', about_page, name="about"),
    # str (not slug): page slugs may be Persian / Arabic (allow_unicode)
    path('p/<str:slug>/', site_page, name="site_page"),
]