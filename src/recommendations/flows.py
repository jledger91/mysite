"""
Prefect flows for recommendations.

`embed_films` embeds every film that's new or has changed since it was last
embedded, then queues a refresh of everyone's lists on Celery. Its deployment
runs after each TMDB sync. The TMDB flows are imported only for their names:
the flow itself embeds whatever is in the films table.

Deployments are registered by prefect-django (`manage.py deploy_flows`) and
run by the worker on the `recommendations` work pool (`PREFECT_DJANGO` in
settings).
"""

from __future__ import annotations

from prefect import get_run_logger, task
from prefect.events import DeploymentEventTrigger
from prefect_django import flow

from ext.django.db.connections import fresh_connections
from ext.prefect.flow_runs import cancel_superseded_runs
from integrations.tmdb.flows.backfill_details import backfill_details
from integrations.tmdb.flows.discover_films import discover_films
from integrations.tmdb.flows.sync_changes import sync_changes
from recommendations.embeddings import embed_films as embed_film_batch
from recommendations.embeddings import films_needing_embeddings, get_embedder
from recommendations.tasks import refresh_all_recommendations

EMBED_BATCH_SIZE = 256

# The TMDB flows that add or change films.
TMDB_SYNC_FLOWS = [sync_changes, discover_films, backfill_details]

AFTER_TMDB_SYNC = DeploymentEventTrigger(
    name="After a TMDB sync",
    expect={"prefect.flow-run.Completed"},
    match_related={
        "prefect.resource.role": "flow",
        "prefect.resource.name": [f.name for f in TMDB_SYNC_FLOWS],
    },
)


@task(retries=2, retry_delay_seconds=30, task_run_name="embed batch {batch}")
def embed_batch(batch: int, batch_size: int) -> int:
    """Embeds the next `batch_size` films needing it; returns how many."""

    with fresh_connections():
        embedder = get_embedder()
        films = films_needing_embeddings(embedder.name)[:batch_size]
        return embed_film_batch(films, embedder)


@flow(
    name="recommendations-embed-films",
    deploy={"concurrency_limit": 1, "triggers": [AFTER_TMDB_SYNC]},
)
def embed_films(batch_size: int = EMBED_BATCH_SIZE, refresh: bool = True) -> int:
    """
    Embeds films that are new or have changed since they were embedded.

    Args:
        batch_size: Films embedded per task.
        refresh: Queue a refresh of every reviewer's recommendations
            afterwards, if any films were embedded.
    """

    logger = get_run_logger()

    # Each TMDB sync triggers a run, so several can queue up behind a long
    # one. This run embeds everything outstanding when it starts, which
    # covers what those queued before now were for.
    if superseded := cancel_superseded_runs():
        logger.info(f"Cancelled waiting runs this one covers: {', '.join(superseded)}")

    total = 0
    batch = 1
    while embedded := embed_batch(batch, batch_size):
        total += embedded
        batch += 1
        logger.info(f"Embedded {total} films so far.")

    logger.info(f"Embedded {total} films.")
    if refresh and total:
        refresh_all_recommendations.delay()
        logger.info("Queued a refresh of every reviewer's recommendations.")

    return total
