from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("config.api_v1_urls", namespace="api")),
    path("oauth/", include("social_django.urls", namespace="social")),
]

# In production nginx serves media; locally runserver needs this (no-op when DEBUG is False).
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
