"""
The `backfill_details` flow: fetches details (runtime, genres, credits) for
films that only came from discover, most-voted first.
"""

from __future__ import annotations

from django.db.models import F
from more_itertools import chunked
from prefect import get_run_logger
from prefect.task_runners import ThreadPoolTaskRunner
from prefect_django import flow

from ext.prefect.futures import sum_results
from films.models import Film
from integrations.tmdb.flows.tasks import (
    DETAIL_BATCH_SIZE,
    MAX_WORKERS,
    sync_film_details,
)


def _films_missing_details(min_votes: int, limit: int | None) -> list[int]:
    """TMDB IDs of films never synced from the detail endpoint, most-voted first."""

    films = Film.objects.filter(details_synced_at__isnull=True, tmdb_id__isnull=False)
    if min_votes:
        films = films.filter(vote_count__gte=min_votes)
    ids = films.order_by(F("vote_count").desc(nulls_last=True), "pk").values_list(
        "tmdb_id", flat=True
    )
    return list(ids[:limit] if limit else ids)


@flow(
    name="tmdb-backfill-details",
    task_runner=ThreadPoolTaskRunner(max_workers=MAX_WORKERS),
)
def backfill_details(min_votes: int = 0, limit: int | None = None) -> int:
    """
    Fetches details (runtime, genres and credits) for films that have only
    come from discover, most-voted first. Re-running resumes where it left
    off.

    Args:
        min_votes: Only films with at least this many TMDB votes.
        limit: At most this many films.
    """

    logger = get_run_logger()
    ids = _films_missing_details(min_votes, limit)
    logger.info(f"{len(ids)} films need details.")

    futures = [
        sync_film_details.submit(batch) for batch in chunked(ids, DETAIL_BATCH_SIZE)
    ]
    total = sum_results(futures, "detail batches")
    logger.info(f"Synced details for {total} films.")
    return total
