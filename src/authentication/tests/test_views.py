import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_login_view_with_valid_credentials(client, user):
    credentials = {
        "username": user.username,
        "password": "password",
    }

    response = client.post(
        reverse("api:auth:login"),
        data=credentials,
    )
    assert response.status_code == 200


def test_login_view_with_invalid_credentials(client, user):
    credentials = {
        "username": user.username,
        "password": "wrong_password",
    }

    response = client.post(
        reverse("api:auth:login"),
        data=credentials,
    )
    assert response.status_code == 400


def test_is_authenticated_with_logged_in_user(user_client):
    response = user_client.post(
        reverse("api:auth:is_authenticated"),
    )

    assert response.status_code == 200
    assert response.data.get("detail") == "Logged in"


def test_is_authenticated_with_logged_out_user(client):
    response = client.post(
        reverse("api:auth:is_authenticated"),
    )

    assert response.status_code == 200
    assert response.data.get("detail") == "Not logged in"


def test_logout(user_client):
    response = user_client.post(
        reverse("api:auth:logout"),
    )
    assert response.status_code == 200

    response = user_client.post(
        reverse("api:auth:is_authenticated"),
    )

    assert response.status_code == 200
    assert response.data.get("detail") == "Not logged in"
