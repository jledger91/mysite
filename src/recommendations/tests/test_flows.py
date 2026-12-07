from unittest import mock

import pytest
from django.core.management import call_command
from prefect.testing.utilities import prefect_test_harness

from films.tests.factories import FilmFactory
from recommendations import flows
from recommendations.management.commands.serve_recommendation_flows import (
    build_deployments,
)
from recommendations.models import FilmEmbedding
from recommendations.tests.conftest import SPACE, make_film
from reviews.models import Review
from users.tests.factories import UserFactory


@pytest.fixture(autouse=True, scope="module")
def prefect_harness():
    with prefect_test_harness():
        yield


def liked_space_film_by(user):
    film = make_film(SPACE, "space liked")
    # bulk_create skips the review signal, so nothing refreshes yet.
    Review.objects.bulk_create([Review(user=user, film=film, rating=9)])
    return film


@pytest.mark.django_db(transaction=True)
def test_embed_films_embeds_in_batches_then_refreshes():
    user = UserFactory()
    liked_space_film_by(user)
    new = [make_film(SPACE, f"space {i}") for i in range(3)]

    assert flows.embed_films(batch_size=2) == 4

    assert FilmEmbedding.objects.count() == 4
    recommended = set(user.recommendations.values_list("film_id", flat=True))
    assert {film.pk for film in new} <= recommended


@pytest.mark.django_db(transaction=True)
def test_embed_films_can_skip_the_refresh():
    user = UserFactory()
    liked_space_film_by(user)

    assert flows.embed_films(refresh=False) == 1
    assert not user.recommendations.exists()


@pytest.mark.django_db(transaction=True)
def test_embed_films_does_not_refresh_when_nothing_changed():
    FilmFactory(poster=None)
    flows.embed_films(refresh=False)

    with mock.patch.object(flows.refresh_all_recommendations, "delay") as refresh:
        assert flows.embed_films() == 0

    refresh.assert_not_called()


def test_embed_films_deployment_runs_after_tmdb_syncs():
    (deployment,) = build_deployments()
    (trigger,) = deployment.triggers

    assert deployment.name == "embed-films"
    assert deployment.concurrency_limit == 1
    assert trigger.expect == {"prefect.flow-run.Completed"}
    assert trigger.model_dump()["match_related"] == {
        "prefect.resource.role": "flow",
        "prefect.resource.name": [
            "tmdb-sync-changes",
            "tmdb-discover-films",
            "tmdb-backfill-details",
        ],
    }


@pytest.mark.parametrize("args, refresh", [([], True), (["--no-refresh"], False)])
def test_embed_films_command_starts_a_deployment_run(args, refresh, capsys):
    flow_run = mock.Mock(id="1234", name="clever-otter")
    flow_run.name = "clever-otter"

    with mock.patch(
        "prefect.deployments.run_deployment", return_value=flow_run
    ) as run_deployment:
        call_command("embed_films", *args)

    run_deployment.assert_called_once_with(
        "recommendations-embed-films/embed-films",
        parameters={"refresh": refresh},
        timeout=0,
    )
    assert "Started flow run clever-otter (1234)." in capsys.readouterr().out
