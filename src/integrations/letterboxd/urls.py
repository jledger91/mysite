from django.urls import include, path
from rest_framework.routers import DefaultRouter

from integrations.letterboxd.views import LetterboxdImportViewSet

app_name = "letterboxd"

router = DefaultRouter()
router.register(r"imports", LetterboxdImportViewSet, basename="imports")

urlpatterns = [
    path("", include(router.urls)),
]
