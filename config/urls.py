from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

admin.site.site_header = "إدارة النظام"
admin.site.site_title = "نظام إدارة العقارات"
admin.site.index_title = "لوحة الإدارة"

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
    path("", include("properties.urls")),
    path("", include("parties.urls")),
    path("", include("contracts.urls")),
    path("", include("accounting.urls")),
    path("", include("maintenance.urls")),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
