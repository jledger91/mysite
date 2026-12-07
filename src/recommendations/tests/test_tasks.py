from unittest import mock

import pytest
from django.core.management import call_command

from films.tests.factories import FilmFactory
from recommendations import tasks
from recommendations.models import FilmEmbedding
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory


def recommended_ids(user):
    return set(user.recommendations.values_list("film_id", flat=True))


def ids(films):
    return {film.pk for film in films}


@pytest.mark.django_db
def test_a_new_review_refreshes_recommendations(
    catalogue, django_capture_on_commit_callbacks
):
    user = UserFactory()

    with django_capture_on_commit_callbacks(execute=True):
        ReviewFactory(user=user, film=catalogue["heist"][0], rating=9)

    assert ids(catalogue["heist"][1:]) <= recommended_ids(user)


@pytest.mark.django_db
def test_a_changed_review_refreshes_recommendations(
    catalogue, django_capture_on_commit_callbacks
):
    user = UserFactory()
    with django_capture_on_commit_callbacks(execute=True):
        review = ReviewFactory(user=user, film=catalogue["heist"][0], rating=9)

    review.rating = 2
    with django_capture_on_commit_callbacks(execute=True):
        review.save()

    # Only a dislike left, and the catalogue has no popular films.
    assert not user.recommendations.exists()


@pytest.mark.django_db
def test_a_deleted_review_refreshes_recommendations(
    catalogue, django_capture_on_commit_callbacks
):
    user = UserFactory()
    with django_capture_on_commit_callbacks(execute=True):
        review = ReviewFactory(user=user, film=catalogue["heist"][0], rating=9)

    with django_capture_on_commit_callbacks(execute=True):
        review.delete()

    assert not user.recommendations.exists()


@pytest.mark.django_db
def test_refreshing_a_deleted_user_does_nothing():
    tasks.refresh_user_recommendations(user_id=999_999)


@pytest.mark.django_db
def test_refresh_all_recommendations_refreshes_every_reviewer(catalogue):
    reviewer = UserFactory(username="reviewer")
    UserFactory(username="lurker")
    ReviewFactory(user=reviewer, film=catalogue["space"][0], rating=9)
    reviewer.recommendations.all().delete()

    assert tasks.refresh_all_recommendations() == 1
    assert ids(catalogue["space"][1:]) <= recommended_ids(reviewer)


@pytest.mark.django_db
def test_nightly_embeds_new_films_then_refreshes(catalogue):
    user = UserFactory()
    ReviewFactory(user=user, film=catalogue["space"][0], rating=9)
    new = FilmFactory(poster=None, synopsis=catalogue["space"][1].synopsis)

    tasks.nightly()

    assert FilmEmbedding.objects.filter(film=new).exists()
    assert new.pk in recommended_ids(user)


@pytest.mark.django_db
def test_embed_films_command_queues_embedding_on_the_embeddings_worker(capsys):
    FilmFactory(poster=None)

    with mock.patch.object(
        tasks.embed_films, "apply_async", wraps=tasks.embed_films.apply_async
    ) as apply_async:
        call_command("embed_films")

    assert apply_async.call_count == 1
    assert tasks.embed_films.queue == "embeddings"
    assert FilmEmbedding.objects.count() == 1
    assert "Queued embedding (task " in capsys.readouterr().out


@pytest.mark.django_db
def test_embed_films_command_can_refresh_afterwards(catalogue, capsys):
    user = UserFactory()
    ReviewFactory(user=user, film=catalogue["space"][0], rating=9)
    user.recommendations.all().delete()

    call_command("embed_films", "--refresh")

    assert ids(catalogue["space"][1:]) <= recommended_ids(user)
    assert "then a refresh of every reviewer's list" in capsys.readouterr().out
