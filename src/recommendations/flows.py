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

import time

import numpy as np
from more_itertools import chunked
from prefect import get_run_logger
from prefect.events import DeploymentEventTrigger
from prefect.futures import PrefectFuture
from prefect.task_runners import ThreadPoolTaskRunner
from prefect_django import flow, task

from ext.prefect.flow_runs import cancel_superseded_runs
from ext.prefect.futures import sum_results
from integrations.tmdb.flows.backfill_details import backfill_details
from integrations.tmdb.flows.discover_films import discover_films
from integrations.tmdb.flows.sync_changes import sync_changes
from recommendations import embedding_index
from recommendations.embeddings import (
    FilmDocument,
    film_ids_needing_embeddings,
    get_embedder,
    load_documents,
    save_embeddings,
)
from recommendations.tasks import refresh_all_recommendations

EMBED_BATCH_SIZE = 1024
PROGRESS_INTERVAL_SECONDS = 60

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


@task(retries=2, retry_delay_seconds=30)
def find_films_to_embed() -> list[int]:
    return film_ids_needing_embeddings(get_embedder().name)


@task(retries=2, retry_delay_seconds=30)
def drop_index_if_worth_it(films_to_embed: int) -> bool:
    if not embedding_index.worth_rebuilding(films_to_embed):
        return False
    return embedding_index.drop_index()


@task(retries=2, retry_delay_seconds=30)
def build_index() -> bool:
    return embedding_index.build_index()


@task(retries=2, retry_delay_seconds=30, task_run_name="load batch {batch}")
def load_batch(batch: int, film_ids: list[int]) -> list[FilmDocument]:
    return load_documents(film_ids, get_embedder().name)


@task(task_run_name="encode batch {batch}")
def encode_batch(batch: int, documents: list[FilmDocument]) -> np.ndarray:
    return get_embedder().embed([document.text for document in documents])


@task(retries=2, retry_delay_seconds=30, task_run_name="save batch {batch}")
def save_batch(batch: int, documents: list[FilmDocument], vectors: np.ndarray) -> int:
    return save_embeddings(documents, vectors)


@flow(
    name="recommendations-embed-films",
    # Loading and saving run in threads while the flow encodes, one batch at
    # a time: the model already uses every core.
    task_runner=ThreadPoolTaskRunner(max_workers=4),
    deploy={"concurrency_limit": 1, "triggers": [AFTER_TMDB_SYNC]},
)
def embed_films(batch_size: int = EMBED_BATCH_SIZE, refresh: bool = True) -> int:
    """
    Embeds films that are new or have changed since they were embedded.

    The films are found once, then embedded in batches: while one batch is
    encoded, the next is loaded and the last saved. When a run embeds a good
    share of films, the embeddings' index is dropped first and rebuilt after,
    which is quicker than updating it film by film (see `embedding_index`).

    Args:
        batch_size: Films embedded per batch.
        refresh: Queue a refresh of every reviewer's recommendations
            afterwards, if any films were embedded.
    """

    logger = get_run_logger()

    # Each TMDB sync triggers a run, so several can queue up behind a long
    # one. This run embeds everything outstanding when it starts, which
    # covers what those queued before now were for.
    if superseded := cancel_superseded_runs():
        logger.info(f"Cancelled waiting runs this one covers: {', '.join(superseded)}")

    film_ids = find_films_to_embed()
    batches = list(chunked(film_ids, batch_size))
    logger.info(f"{len(film_ids)} films need embeddings, in {len(batches)} batches.")

    if drop_index_if_worth_it(len(film_ids)):
        logger.info("Dropped the embeddings' index, to rebuild once they're saved.")

    progress = _Progress(len(film_ids), logger)
    try:
        total = _embed_batches(batches, progress)
    finally:
        # Also repairs the index if an earlier run stopped before rebuilding.
        started = time.monotonic()
        if build_index():
            logger.info(
                f"Built the embeddings' index in {_duration(time.monotonic() - started)}."
            )

    logger.info(f"Embedded {total} films in {progress.elapsed_text()}.")
    if refresh and total:
        refresh_all_recommendations.delay()
        logger.info("Queued a refresh of every reviewer's recommendations.")

    return total


def _embed_batches(batches: list[list[int]], progress: _Progress) -> int:
    """Loads the next batch and saves the last while each one encodes."""

    saves: list[PrefectFuture[int]] = []
    next_load = load_batch.submit(1, batches[0]) if batches else None
    for number in range(1, len(batches) + 1):
        documents = next_load.result()
        if number < len(batches):
            next_load = load_batch.submit(number + 1, batches[number])
        vectors = encode_batch(number, documents)
        saves.append(save_batch.submit(number, documents, vectors))
        progress.add(len(documents))

    return sum_results(saves, "saves")


def _duration(seconds: float) -> str:
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes} min {seconds} s" if minutes else f"{seconds} s"


class _Progress:
    """Logs how far through a run is, at most once a minute."""

    def __init__(self, total: int, logger):
        self.total = total
        self.done = 0
        self.logger = logger
        self.started = self.last_logged = time.monotonic()

    def add(self, count: int) -> None:
        self.done += count
        now = time.monotonic()
        due = now - self.last_logged >= PROGRESS_INTERVAL_SECONDS
        if not due or self.done >= self.total:
            return

        self.last_logged = now
        rate = self.done / (now - self.started)
        minutes_left = (self.total - self.done) / rate / 60
        self.logger.info(
            f"Encoded {self.done:,} of {self.total:,} films "
            f"({self.done / self.total:.0%}), {rate:.0f} films/s, "
            f"about {minutes_left:.0f} min left."
        )

    def elapsed_text(self) -> str:
        return _duration(time.monotonic() - self.started)
