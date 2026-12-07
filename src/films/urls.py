from django.urls import include, path
from rest_framework.routers import DefaultRouter

from films.views import FilmsViewSet

app_name = "films"

router = DefaultRouter()
router.register(r"", FilmsViewSet, basename="films")

urlpatterns = [
    path("", include(router.urls)),
]
