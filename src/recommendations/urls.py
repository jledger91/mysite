from django.urls import include, path
from rest_framework.routers import DefaultRouter

from recommendations.views import RecommendationViewSet

app_name = "recommendations"

router = DefaultRouter()
router.register(r"", RecommendationViewSet, basename="recommendations")

urlpatterns = [
    path("", include(router.urls)),
]
