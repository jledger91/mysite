import pytest
from django.urls import reverse

from films.tests.factories import FilmFactory
from users.tests.fixtures import staff, user


@pytest.mark.django_db
def test_films_get_as_unauthenticated_user(client):
    film = FilmFactory(poster=None)

    response = client.get(reverse("api:films:films-list"))
    assert response.status_code == 200

    response = client.get(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 200


@pytest.mark.django_db
def test_films_post_as_unauthenticated_user(client):
    film = {
        "title": "TestFilm",
        "release_date": "2020-01-01",
        "duration": "02:30:00",
    }

    response = client.post(reverse("api:films:films-list"), data=film)
    assert response.status_code == 403


@pytest.mark.django_db
def test_films_post_as_authenticated_user(client, user):
    client.force_login(user)

    film = {
        "title": "TestFilm",
        "release_date": "2020-01-01",
        "duration": "02:30:00",
    }

    response = client.post(reverse("api:films:films-list"), data=film)
    assert response.status_code == 403


@pytest.mark.django_db
def test_films_post_as_staff_user(client, staff):
    client.force_login(staff)

    film = {
        "title": "TestFilm",
        "release_date": "2020-01-01",
        "duration": "02:30:00",
    }

    response = client.post(reverse("api:films:films-list"), data=film)
    assert response.status_code == 201


@pytest.mark.django_db
def test_films_patch_as_unauthenticated_user(client):
    film = FilmFactory(poster=None)

    film_edit = {
        "title": "TestFilmEdit",
    }

    response = client.patch(
        reverse("api:films:films-detail", args=[film.pk]),
        data=film_edit,
        content_type="application/json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_films_patch_as_authenticated_user(client, user):
    client.force_login(user)

    film = FilmFactory(poster=None)

    film_edit = {
        "title": "TestFilmEdit",
    }

    response = client.patch(
        reverse("api:films:films-detail", args=[film.pk]),
        data=film_edit,
        content_type="application/json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_films_patch_as_staff_user(client, staff):
    client.force_login(staff)

    film = FilmFactory(poster=None)

    film_edit = {
        "title": "TestFilmEdit",
    }

    response = client.patch(
        reverse("api:films:films-detail", args=[film.pk]),
        data=film_edit,
        content_type="application/json",
    )
    assert response.status_code == 200


@pytest.mark.django_db
def test_films_delete_as_unauthenticated_user(client):
    film = FilmFactory(poster=None)

    response = client.delete(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 403


@pytest.mark.django_db
def test_films_delete_as_authenticated_user(client, user):
    client.force_login(user)

    film = FilmFactory(poster=None)

    response = client.delete(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 403


@pytest.mark.django_db
def test_films_delete_as_staff_user(client, staff):
    client.force_login(staff)

    film = FilmFactory(poster=None)

    response = client.delete(reverse("api:films:films-detail", args=[film.pk]))
    assert response.status_code == 204


@pytest.mark.django_db
def test_films_list_their_credits(client):
    from films.models import Credit
    from people.tests.factories import CreditFactory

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


@pytest.mark.django_db
def test_films_can_be_filtered_by_person_and_role(client):
    from films.models import Credit
    from people.tests.factories import CreditFactory, PersonFactory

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


@pytest.mark.django_db
def test_listing_films_does_not_query_per_film(client, django_assert_max_num_queries):
    from people.tests.factories import CreditFactory
    from reviews.tests.factories import ReviewFactory

    for film in FilmFactory.create_batch(5, poster=None):
        CreditFactory.create_batch(3, film=film)
        ReviewFactory.create_batch(2, film=film)

    # Count, page, genres, credits and people.
    with django_assert_max_num_queries(5):
        response = client.get(reverse("api:films:films-list"))

    assert response.status_code == 200
    assert response.json()["count"] == 5
