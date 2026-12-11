import pytest
from django.urls import reverse

from films.models import Credit
from films.tests.factories import FilmFactory, GenreFactory
from people.tests.factories import CreditFactory, PersonFactory
from reviews.tests.factories import ReviewFactory

pytestmark = pytest.mark.django_db


def test_films_get_as_unauthenticated_user(client):
    film = FilmFactory(poster_url=None)

    response = client.get(reverse("api:films:films-list"))
    assert response.status_code == 200

    response = client.get(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 200


def test_films_post_as_unauthenticated_user(client):
    film = {
        "title": "TestFilm",
        "release_date": "2020-01-01",
        "duration": "02:30:00",
    }

    response = client.post(reverse("api:films:films-list"), data=film)
    assert response.status_code == 403


def test_films_post_as_authenticated_user(user_client):
    film = {
        "title": "TestFilm",
        "release_date": "2020-01-01",
        "duration": "02:30:00",
    }

    response = user_client.post(reverse("api:films:films-list"), data=film)
    assert response.status_code == 403


def test_films_post_as_staff_user(client, staff):
    client.force_login(staff)

    film = {
        "title": "TestFilm",
        "release_date": "2020-01-01",
        "duration": "02:30:00",
    }

    response = client.post(reverse("api:films:films-list"), data=film)
    assert response.status_code == 201


def test_films_patch_as_unauthenticated_user(client):
    film = FilmFactory(poster_url=None)

    film_edit = {
        "title": "TestFilmEdit",
    }

    response = client.patch(
        reverse("api:films:films-detail", args=[film.pk]),
        data=film_edit,
        content_type="application/json",
    )
    assert response.status_code == 403


def test_films_patch_as_authenticated_user(user_client):
    film = FilmFactory(poster_url=None)

    film_edit = {
        "title": "TestFilmEdit",
    }

    response = user_client.patch(
        reverse("api:films:films-detail", args=[film.pk]),
        data=film_edit,
        content_type="application/json",
    )
    assert response.status_code == 403


def test_films_patch_as_staff_user(client, staff):
    client.force_login(staff)

    film = FilmFactory(poster_url=None)

    film_edit = {
        "title": "TestFilmEdit",
    }

    response = client.patch(
        reverse("api:films:films-detail", args=[film.pk]),
        data=film_edit,
        content_type="application/json",
    )
    assert response.status_code == 200


def test_films_delete_as_unauthenticated_user(client):
    film = FilmFactory(poster_url=None)

    response = client.delete(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 403


def test_films_delete_as_authenticated_user(user_client):
    film = FilmFactory(poster_url=None)

    response = user_client.delete(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 403


def test_films_delete_as_staff_user(client, staff):
    client.force_login(staff)

    film = FilmFactory(poster_url=None)

    response = client.delete(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 204


def test_films_list_their_credits(client):
    credit = CreditFactory(
        role=Credit.Role.ACTOR,
        character="Ripley",
        billing_order=0,
        person__name="Sigourney Weaver",
    )

    response = client.get(reverse("api:films:films-detail", args=[credit.film.pk]))

    assert response.json()["credits"] == [
        {
            "person": credit.person.pk,
            "personName": "Sigourney Weaver",
            "role": "actor",
            "character": "Ripley",
            "billingOrder": 0,
        }
    ]


def test_films_can_be_filtered_by_person_and_role(client):
    clint = PersonFactory(name="Clint Eastwood")
    directed_and_starred = CreditFactory(person=clint, role=Credit.Role.DIRECTOR).film
    CreditFactory(person=clint, film=directed_and_starred, role=Credit.Role.ACTOR)
    starred = CreditFactory(person=clint, role=Credit.Role.ACTOR).film
    CreditFactory(role=Credit.Role.DIRECTOR)

    def film_ids(params):
        response = client.get(reverse("api:films:films-list"), params)
        return sorted(film["id"] for film in response.json()["results"])

    # Once each, though Clint has two credits on one of them.
    assert film_ids({"person": clint.pk}) == sorted(
        [directed_and_starred.pk, starred.pk]
    )
    assert film_ids({"person": clint.pk, "role": "director"}) == [
        directed_and_starred.pk
    ]


def test_films_can_be_filtered_by_genre(client):
    horror, comedy = GenreFactory(name="Horror"), GenreFactory(name="Comedy")
    scary = FilmFactory(poster_url=None, genres=[horror])
    funny = FilmFactory(poster_url=None, genres=[comedy])
    both = FilmFactory(poster_url=None, genres=[horror, comedy])
    FilmFactory(poster_url=None)

    def film_ids(params):
        response = client.get(reverse("api:films:films-list"), params)
        assert response.json()["count"] == len(response.json()["results"])
        return sorted(film["id"] for film in response.json()["results"])

    assert film_ids({"genre": "Horror"}) == sorted([scary.pk, both.pk])
    # Once each, though one film has both genres.
    assert film_ids({"genre": ["Horror", "Comedy"]}) == sorted(
        [scary.pk, funny.pk, both.pk]
    )


def test_films_have_their_average_review_score(client):
    reviewed = FilmFactory(poster_url=None)
    ReviewFactory(film=reviewed, rating=6)
    ReviewFactory(film=reviewed, rating=9)
    unreviewed = FilmFactory(poster_url=None)

    response = client.get(reverse("api:films:films-list"))

    scores = {f["id"]: f["averageScore"] for f in response.json()["results"]}
    assert scores == {reviewed.pk: 7.5, unreviewed.pk: None}


def test_listing_films_does_not_query_per_film(client, django_assert_max_num_queries):
    for film in FilmFactory.create_batch(5, poster_url=None):
        CreditFactory.create_batch(3, film=film)
        ReviewFactory.create_batch(2, film=film)

    # Count, page, genres, credits and people.
    with django_assert_max_num_queries(5):
        response = client.get(reverse("api:films:films-list"))

    assert response.status_code == 200
    assert response.json()["count"] == 5


def test_browsable_films_page_does_not_list_every_person(client):
    PersonFactory(name="Uncredited Person")

    response = client.get(reverse("api:films:films-list"), HTTP_ACCEPT="text/html")

    assert response.status_code == 200
    assert b"Uncredited Person" not in response.content


def test_films_link_to_their_tmdb_poster(client):
    film = FilmFactory(poster_url="/d43fvHQsIMa4kpyhKXw0haEJIvI.jpg")
    FilmFactory(poster_url=None)

    response = client.get(reverse("api:films:films-list"))

    posters = {f["id"]: f["posterUrl"] for f in response.json()["results"]}
    assert posters[film.pk] == (
        "https://image.tmdb.org/t/p/w500/d43fvHQsIMa4kpyhKXw0haEJIvI.jpg"
    )
    assert None in posters.values()
