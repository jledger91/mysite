from unittest import mock

import pytest
from django.core.management import call_command
from prefect_django.registry import registry

from films.tests.factories import FilmFactory
from integrations.tmdb.flows.backfill_details import backfill_details
from integrations.tmdb.flows.discover_films import discover_films
from integrations.tmdb.flows.sync_changes import sync_changes
from recommendations import embedding_index, flows
from recommendations.models import FilmEmbedding
from recommendations.tests.helpers import SPACE, make_film
from reviews.models import Review
from users.tests.factories import UserFactory

pytestmark = pytest.mark.usefixtures("prefect_harness")


def liked_space_film_by(user):
    film = make_film(SPACE, "space liked")
    # Saved directly, not through the API, so nothing refreshes yet.
    Review.objects.bulk_create([Review(user=user, film=film, rating=9)])
    return film


@pytest.mark.django_db(transaction=True)
class TestEmbedFilms:
    """The `embed_films` flow."""

    def test_embeds_in_batches_then_refreshes(self):
        user = UserFactory()
        liked_space_film_by(user)
        new = [make_film(SPACE, f"space {i}") for i in range(3)]

        assert flows.embed_films(batch_size=2) == 4

        assert FilmEmbedding.objects.count() == 4
        recommended = set(user.recommendations.values_list("film_id", flat=True))
        assert {film.pk for film in new} <= recommended

    def test_can_skip_the_refresh(self):
        user = UserFactory()
        liked_space_film_by(user)

        assert flows.embed_films(refresh=False) == 1
        assert not user.recommendations.exists()

    def test_does_not_refresh_when_nothing_changed(self):
        FilmFactory(poster_url=None)
        flows.embed_films(refresh=False)

        with mock.patch.object(flows.refresh_all_recommendations, "delay") as refresh:
            assert flows.embed_films() == 0

        refresh.assert_not_called()

    def test_rebuilds_the_index_around_a_big_run(self):
        make_film(SPACE, "space")
        drop = mock.patch.object(
            embedding_index, "drop_index", wraps=embedding_index.drop_index
        )

        with drop as dropped:
            flows.embed_films(refresh=False)

        dropped.assert_called_once()
        assert embedding_index._index_state() is True

    def test_keeps_the_index_for_a_small_run(self, monkeypatch):
        monkeypatch.setattr(embedding_index, "REBUILD_FRACTION", 0.5)
        for i in range(3):
            make_film(SPACE, f"space {i}")
        flows.embed_films(refresh=False)
        make_film(SPACE, "one more")

        with mock.patch.object(embedding_index, "drop_index") as dropped:
            assert flows.embed_films(refresh=False) == 1

        dropped.assert_not_called()

    def test_rebuilds_the_index_when_embedding_fails(self):
        make_film(SPACE, "space")
        failing = mock.patch.object(
            flows, "_embed_batches", side_effect=RuntimeError("encoder broke")
        )

        with failing, pytest.raises(RuntimeError, match="encoder broke"):
            flows.embed_films(refresh=False)

        assert embedding_index._index_state() is True


def test_embed_films_deployment_runs_after_tmdb_syncs():
    entry = next(e for e in registry if e.flow is flows.embed_films)
    (trigger,) = entry.options["triggers"]

    assert entry.entrypoint == "recommendations.flows.embed_films"
    assert entry.options["concurrency_limit"] == 1
    assert trigger.expect == {"prefect.flow-run.Completed"}
    assert trigger.model_dump()["match_related"] == {
        "prefect.resource.role": "flow",
        "prefect.resource.name": [
            sync_changes.name,
            discover_films.name,
            backfill_details.name,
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
        f"{flows.embed_films.name}/{flows.embed_films.name}",
        parameters={"refresh": refresh},
        timeout=0,
    )
    assert "Started flow run clever-otter (1234)." in capsys.readouterr().out
