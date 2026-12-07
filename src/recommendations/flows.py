"""
Prefect flows for recommendations.

`embed_films` embeds every film that's new or has changed since it was last
embedded, then queues a refresh of everyone's lists on Celery. Its deployment
runs after each TMDB sync (see `serve_recommendation_flows`), but nothing here
depends on TMDB: it embeds whatever is in the films table.
"""

from __future__ import annotations

from django.db import close_old_connections
from prefect import flow, get_run_logger, task

from recommendations.embeddings import embed_films as embed_film_batch
from recommendations.embeddings import (
    films_needing_embeddings,
    get_embedder,
)
from recommendations.tasks import refresh_all_recommendations

EMBED_FILMS_FLOW_NAME = "recommendations-embed-films"
EMBED_FILMS_DEPLOYMENT = f"{EMBED_FILMS_FLOW_NAME}/embed-films"
EMBED_BATCH_SIZE = 256


@task(retries=2, retry_delay_seconds=30, task_run_name="embed batch {batch}")
def embed_batch(batch: int, batch_size: int) -> int:
    """Embeds the next `batch_size` films needing it; returns how many."""

    close_old_connections()
    try:
        embedder = get_embedder()
        films = films_needing_embeddings(embedder.name)[:batch_size]
        return embed_film_batch(films, embedder)
    finally:
        close_old_connections()


@flow(name=EMBED_FILMS_FLOW_NAME)
def embed_films(batch_size: int = EMBED_BATCH_SIZE, refresh: bool = True) -> int:
    """
    Embeds films that are new or have changed since they were embedded.

    Args:
        batch_size: Films embedded per task.
        refresh: Queue a refresh of every reviewer's recommendations
            afterwards, if any films were embedded.
    """

    logger = get_run_logger()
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
