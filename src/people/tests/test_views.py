import datetime

import pytest
from django.urls import reverse

from films.models import Credit
from people.tests.factories import CreditFactory, PersonFactory
from users.tests.fixtures import staff

LIST_URL = reverse("api:people:people-list")


@pytest.mark.django_db
def test_people_are_listed_with_their_credits(client):
    ridley = PersonFactory(name="Ridley Scott")
    alien = CreditFactory(
        person=ridley,
        role=Credit.Role.DIRECTOR,
        film__title="Alien",
        film__release_date=datetime.date(1979, 5, 25),
    ).film
    blade_runner = CreditFactory(
        person=ridley,
        role=Credit.Role.DIRECTOR,
        film__title="Blade Runner",
        film__release_date=datetime.date(1982, 6, 25),
    ).film

    response = client.get(reverse("api:people:people-detail", args=[ridley.pk]))

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Ridley Scott"
    # Newest film first.
    assert [(c["film"], c["filmTitle"], c["role"]) for c in body["credits"]] == [
        (blade_runner.pk, "Blade Runner", "director"),
        (alien.pk, "Alien", "director"),
    ]


@pytest.mark.django_db
def test_people_can_be_filtered_by_name(client):
    PersonFactory(name="Sigourney Weaver")
    PersonFactory(name="Tom Skerritt")

    response = client.get(LIST_URL, {"name": "weaver"})

    assert [p["name"] for p in response.json()["results"]] == ["Sigourney Weaver"]


@pytest.mark.django_db
def test_people_are_read_only(client, staff):
    client.force_login(staff)

    response = client.post(LIST_URL, {"name": "Someone"})

    assert response.status_code == 405
