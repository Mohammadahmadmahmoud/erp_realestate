from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("home/", views.LandingPageView.as_view(), name="landing"),
    path("", views.Dashboard.as_view(), name="dashboard"),
    path("search/", views.GlobalSearch.as_view(), name="search"),
    path("settings/", views.SettingsView.as_view(), name="settings"),
]
