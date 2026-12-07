import pytest
from django.urls import reverse

from recommendations.engine import generate_recommendations
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory
from users.tests.fixtures import user

LIST_URL = reverse("api:recommendations:recommendations-list")
REFRESH_URL = reverse("api:recommendations:recommendations-refresh")


@pytest.mark.django_db
def test_recommendations_require_authentication(client):
    assert client.get(LIST_URL).status_code == 403
    assert client.post(REFRESH_URL).status_code == 403


@pytest.mark.django_db
def test_recommendations_are_generated_on_first_request(client, user, catalogue):
    client.force_login(user)
    liked = catalogue["space"][0]
    ReviewFactory(user=user, film=liked, rating=9)

    response = client.get(LIST_URL)

    assert response.status_code == 200
    first = response.json()["results"][0]
    assert first["user"] == user.pk
    assert first["rank"] == 1
    assert first["reason"] == f"Because you rated {liked} 9/10"
    assert first["film"]["id"] in {film.pk for film in catalogue["space"]}
    assert "genres" in first["film"]


@pytest.mark.django_db
def test_users_only_see_their_own_recommendations(client, user, catalogue):
    other = UserFactory(username="other")
    ReviewFactory(user=other, film=catalogue["space"][0], rating=9)
    generate_recommendations(other)
    client.force_login(user)

    response = client.get(LIST_URL)

    # `user` has no reviews and the catalogue has no popular films.
    assert response.json()["count"] == 0


@pytest.mark.django_db
def test_refresh_regenerates_recommendations(client, user, catalogue):
    client.force_login(user)
    ReviewFactory(user=user, film=catalogue["space"][0], rating=9)
    client.get(LIST_URL)
    recommended = catalogue["space"][1]
    # Watching a film deletes its recommendation; the refresh it queues
    # isn't run here, as the test transaction never commits.
    user.watched_films.create(film=recommended)

    response = client.post(REFRESH_URL)

    assert response.status_code == 200
    films = [r["film"]["id"] for r in response.json()["results"]]
    assert recommended.pk not in films
    assert len(films) == 10


@pytest.mark.django_db
def test_listing_recommendations_does_not_query_per_film(
    client, user, catalogue, django_assert_max_num_queries
):
    from people.tests.factories import CreditFactory

    client.force_login(user)
    ReviewFactory(user=user, film=catalogue["space"][0], rating=9)
    for films in catalogue.values():
        for film in films:
            CreditFactory.create_batch(3, film=film)
    generate_recommendations(user)

    # Session, user, count, page, genres, credits and people: a fixed number
    # however many films and credits are on the page.
    with django_assert_max_num_queries(10):
        response = client.get(LIST_URL)

    assert response.status_code == 200
    assert response.json()["count"] > 1
    assert all(r["film"]["credits"] for r in response.json()["results"])
