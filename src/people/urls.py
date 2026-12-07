from django.urls import include, path
from rest_framework.routers import DefaultRouter

from people.views import PersonViewSet

app_name = "people"

router = DefaultRouter()
router.register(r"", PersonViewSet, basename="people")

urlpatterns = [
    path("", include(router.urls)),
]
