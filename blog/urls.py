from django.urls import path
from .views import about_page, homePage

urlpatterns = [
    path('' , homePage , name="home"),
    path('about/', about_page, name="about"),
]