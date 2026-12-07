import pytest
from django.urls import reverse

from recommendations import tasks
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def recommended_ids(user):
    return set(user.recommendations.values_list("film_id", flat=True))


def ids(films):
    return {film.pk for film in films}


REVIEWS_URL = reverse("api:reviews:reviews-list")


def review_url(review_id):
    return reverse("api:reviews:reviews-detail", args=[review_id])


def post_review(client, user, film, rating):
    response = client.post(
        REVIEWS_URL,
        {"user": user.pk, "film": film.pk, "rating": rating},
        content_type="application/json",
    )
    assert response.status_code == 201
    return response.json()["id"]


class TestRefreshTriggers:
    """What a user does that refreshes their recommendations."""

    def test_a_new_review_refreshes_recommendations(
        self, user_client, user, catalogue, django_capture_on_commit_callbacks
    ):

        with django_capture_on_commit_callbacks(execute=True):
            post_review(user_client, user, catalogue["heist"][0], 9)

        assert ids(catalogue["heist"][1:]) <= recommended_ids(user)

    def test_a_changed_review_refreshes_recommendations(
        self, user_client, user, catalogue, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            review_id = post_review(user_client, user, catalogue["heist"][0], 9)

        with django_capture_on_commit_callbacks(execute=True):
            response = user_client.patch(
                review_url(review_id), {"rating": 2}, content_type="application/json"
            )
        assert response.status_code == 200

        # Only a dislike left, and the catalogue has no popular films.
        assert not user.recommendations.exists()

    def test_a_deleted_review_refreshes_recommendations(
        self, user_client, user, catalogue, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            review_id = post_review(user_client, user, catalogue["heist"][0], 9)

        with django_capture_on_commit_callbacks(execute=True):
            assert user_client.delete(review_url(review_id)).status_code == 204

        assert not user.recommendations.exists()

    def test_watching_a_film_removes_it_at_once_then_refreshes(
        self, user_client, user, catalogue, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            post_review(user_client, user, catalogue["heist"][0], 9)
        watched = catalogue["heist"][1]
        assert watched.pk in recommended_ids(user)

        with django_capture_on_commit_callbacks() as refresh:
            response = user_client.post(
                reverse("api:users:users-add-to-watched", args=[user.pk]),
                {"film_id": watched.pk},
                content_type="application/json",
            )
        assert response.status_code == 201, response.content
        # Gone before the refresh runs, so it's never shown again.
        assert watched.pk not in recommended_ids(user)

        assert len(refresh) == 1
        user.recommendations.all().delete()
        refresh[0]()
        # The refresh rebuilt the list, still without the watched film.
        assert user.recommendations.exists()
        assert watched.pk not in recommended_ids(user)


def test_refreshing_a_deleted_user_does_nothing():
    tasks.refresh_user_recommendations(user_id=999_999)


def test_refresh_all_recommendations_refreshes_every_reviewer(catalogue):
    reviewer = UserFactory(username="reviewer")
    UserFactory(username="lurker")
    ReviewFactory(user=reviewer, film=catalogue["space"][0], rating=9)
    reviewer.recommendations.all().delete()

    assert tasks.refresh_all_recommendations() == 1
    assert ids(catalogue["space"][1:]) <= recommended_ids(reviewer)
