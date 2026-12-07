from django.urls import include, path

from config.views import ConfigView

app_name = "api_v1"

urlpatterns = [
    path("auth/", include("authentication.urls", namespace="auth")),
    path("config/", ConfigView.as_view(), name="config"),
    path("films/", include("films.urls", namespace="films")),
    path(
        "letterboxd/",
        include("integrations.letterboxd.urls", namespace="letterboxd"),
    ),
    path("people/", include("people.urls", namespace="people")),
    path(
        "recommendations/",
        include("recommendations.urls", namespace="recommendations"),
    ),
    path("reviews/", include("reviews.urls", namespace="reviews")),
    path("users/", include("users.urls", namespace="users")),
]
