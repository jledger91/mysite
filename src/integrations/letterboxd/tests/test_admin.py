import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from films.tests.factories import FilmFactory
from integrations.letterboxd.models import LetterboxdImport
from integrations.letterboxd.tests.conftest import export_zip, ratings_csv
from reviews.models import Review
from users.tests.factories import UserFactory

ADD_URL = reverse("admin:letterboxd_letterboxdimport_add")


@pytest.mark.django_db
def test_admin_upload_imports_ratings_for_the_chosen_user(
    admin_client, django_capture_on_commit_callbacks
):
    user = UserFactory()
    alien = FilmFactory(
        poster=None, title="Alien", release_date=datetime.date(1979, 5, 25)
    )
    file = SimpleUploadedFile(
        "export.zip", export_zip(ratings_csv(("Alien", "1979", "4")))
    )

    with django_capture_on_commit_callbacks(execute=True):
        response = admin_client.post(ADD_URL, {"user": user.pk, "file": file})

    assert response.status_code == 302
    job = LetterboxdImport.objects.get()
    assert (job.user, job.status, job.imported_count) == (
        user,
        LetterboxdImport.Status.COMPLETED,
        1,
    )
    assert Review.objects.get(user=user, film=alien).rating == 8


@pytest.mark.django_db
def test_admin_upload_rejects_invalid_files(admin_client):
    user = UserFactory()
    file = SimpleUploadedFile("ratings.csv", b"Title,Score\nAlien,4\n")

    response = admin_client.post(ADD_URL, {"user": user.pk, "file": file})

    assert response.status_code == 200
    assert "isn&#x27;t a Letterboxd ratings.csv" in response.content.decode()
    assert not LetterboxdImport.objects.exists()


@pytest.mark.django_db
def test_admin_upload_form_and_import_pages_render(admin_client):
    job = LetterboxdImport.objects.create(
        user=UserFactory(), unmatched=[{"name": "Nope", "year": 2001}]
    )

    add = admin_client.get(ADD_URL)
    view = admin_client.get(
        reverse("admin:letterboxd_letterboxdimport_change", args=[job.pk])
    )

    assert add.status_code == 200
    assert 'type="file"' in add.content.decode()
    assert view.status_code == 200
    assert "Nope" in view.content.decode()
    assert 'name="_save"' not in view.content.decode()
