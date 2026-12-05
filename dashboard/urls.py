from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("stats/", views.stats, name="stats"),
    path("last-stock/", views.last_stock, name="last_stock"),
    path("login/", views.PanelLogin.as_view(), name="login"),
    path("logout/", views.panel_logout, name="logout"),
    path("r/<slug:key>/", views.resource_list, name="list"),
    path("r/<slug:key>/new/", views.resource_edit, name="new"),
    path("r/<slug:key>/<int:pk>/", views.resource_edit, name="edit"),
    path("r/<slug:key>/<int:pk>/delete/", views.resource_delete, name="delete"),
    path("r/<slug:key>/<int:pk>/set/<slug:field>/<slug:value>/", views.resource_quick, name="quick"),
]