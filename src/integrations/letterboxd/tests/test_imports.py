import datetime
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from films.tests.factories import FilmFactory
from integrations.letterboxd.models import LetterboxdImport
from integrations.letterboxd.tests.helpers import export_zip, ratings_csv
from reviews.models import Review
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

IMPORTS_URL = reverse("api:letterboxd:imports-list")


def film(title, year, **kwargs):
    return FilmFactory(
        poster=None, title=title, release_date=datetime.date(year, 6, 1), **kwargs
    )


def upload(client, data: bytes, name="ratings.csv", capture=None):
    file = SimpleUploadedFile(name, data)
    if capture is None:
        return client.post(IMPORTS_URL, {"file": file})
    with capture(execute=True):
        return client.post(IMPORTS_URL, {"file": file})


def test_imports_ratings_as_reviews_out_of_ten(
    user_client, user, django_capture_on_commit_callbacks
):
    alien, heat = film("Alien", 1979), film("Heat", 1995)

    response = upload(
        user_client,
        ratings_csv(("Alien", "1979", "4.5"), ("Heat", "1995", "3")),
        capture=django_capture_on_commit_callbacks,
    )

    assert response.status_code == 201
    job = LetterboxdImport.objects.get(pk=response.json()["id"])
    assert job.status == LetterboxdImport.Status.COMPLETED
    assert job.imported_count == 2
    assert set(
        Review.objects.filter(user=user).values_list("film", "rating", "review")
    ) == {(alien.pk, 9, None), (heat.pk, 6, None)}


def test_imports_from_an_export_zip(
    user_client, user, django_capture_on_commit_callbacks
):
    film("Alien", 1979)

    response = upload(
        user_client,
        export_zip(ratings_csv(("Alien", "1979", "5"))),
        name="letterboxd-export.zip",
        capture=django_capture_on_commit_callbacks,
    )

    assert response.status_code == 201
    assert Review.objects.get(user=user).rating == 10


def test_existing_reviews_are_kept_and_unmatched_films_reported(
    user_client, user, django_capture_on_commit_callbacks
):
    alien = film("Alien", 1979)
    film("Heat", 1995)
    ReviewFactory(user=user, film=alien, rating=3, review="Not for me.")

    response = upload(
        user_client,
        ratings_csv(
            ("Alien", "1979", "5"), ("Heat", "1995", "4"), ("Nope", "2001", "2")
        ),
        capture=django_capture_on_commit_callbacks,
    )

    job = user_client.get(
        reverse("api:letterboxd:imports-detail", args=[response.json()["id"]])
    ).json()
    assert job["status"] == "completed"
    assert job["ratingCount"] == 3
    assert (job["importedCount"], job["skippedCount"]) == (1, 1)
    assert job["unmatched"] == [{"name": "Nope", "year": 2001}]
    assert Review.objects.get(user=user, film=alien).rating == 3


def test_recommendations_are_refreshed_once_per_import(
    user_client, user, django_capture_on_commit_callbacks
):
    film("Alien", 1979)
    film("Heat", 1995)

    with mock.patch(
        "recommendations.tasks.refresh_user_recommendations.delay"
    ) as refresh:
        upload(
            user_client,
            ratings_csv(("Alien", "1979", "4"), ("Heat", "1995", "4")),
            capture=django_capture_on_commit_callbacks,
        )

    # Once for the import, not once per review.
    refresh.assert_called_once_with(user.pk)


def test_a_failed_import_is_recorded(
    user_client, user, django_capture_on_commit_callbacks
):
    # Eager Celery logs the task's exception rather than raising it.
    with mock.patch(
        "integrations.letterboxd.tasks.import_ratings", side_effect=RuntimeError("boom")
    ):
        upload(
            user_client,
            ratings_csv(("Alien", "1979", "4")),
            capture=django_capture_on_commit_callbacks,
        )

    job = LetterboxdImport.objects.get(user=user)
    assert (job.status, job.error) == (LetterboxdImport.Status.FAILED, "boom")


@pytest.mark.parametrize(
    "data, error",
    [
        (b"Title,Score\nAlien,4\n", "isn't a Letterboxd ratings.csv"),
        (ratings_csv(), "has no ratings"),
    ],
)
def test_invalid_uploads_are_rejected(user_client, data, error):
    response = upload(user_client, data)

    assert response.status_code == 400
    assert error in response.json()["file"][0]
    assert not LetterboxdImport.objects.exists()


def test_imports_require_authentication(client):
    response = upload(client, ratings_csv(("Alien", "1979", "4")))

    assert response.status_code == 403


def test_users_only_see_their_own_imports(client, user):
    LetterboxdImport.objects.create(user=UserFactory(username="other"))
    mine = LetterboxdImport.objects.create(user=user)
    client.force_login(user)

    response = client.get(IMPORTS_URL)

    assert [job["id"] for job in response.json()["results"]] == [mine.pk]
