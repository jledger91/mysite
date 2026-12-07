"""
Prefect flows for syncing films from TMDB.

- `discover_films`: a parameterized backfill (countries, years, language,
  genres) over `/discover/movie`.
- `sync_changes`: a daily incremental sync over `/movie/changes`.
- `backfill_details`: fetches details (runtime, genres, credits) for films
  that only came from discover, most-voted first.

Deployments are served by `manage.py serve_tmdb_flows`, and the flows can be
run directly with `manage.py sync_with_tmdb`. Django is set up by the
`prefect-django` plugin (packages/prefect-django) when Prefect is imported.
"""

from __future__ import annotations

import datetime
import logging
from typing import NamedTuple

from django.db import close_old_connections
from more_itertools import chunked
from prefect import flow, get_run_logger, task
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import (
    FlowFilter,
    FlowFilterName,
    FlowRunFilter,
    FlowRunFilterState,
    FlowRunFilterStateType,
)
from prefect.client.schemas.objects import StateType
from prefect.client.schemas.sorting import FlowRunSort
from prefect.futures import PrefectFuture, wait
from prefect.task_runners import ThreadPoolTaskRunner
from requests import HTTPError

from integrations.tmdb.api_clients import (
    MAX_CHANGES_WINDOW_DAYS,
    MAX_PAGES,
    MAX_RESULTS,
    TmdbApiClient,
)
from integrations.tmdb.endpoint_schemas import (
    TmdbFilmDetail,
    TmdbGenre,
    parse_films,
    upsert_films,
    upsert_genres,
)
from integrations.tmdb.filters import EARLIEST_YEAR, DiscoverFilters

YEARS_PER_PARTITION = 10
DETAIL_BATCH_SIZE = 100
MAX_WORKERS = 8
SYNC_CHANGES_FLOW_NAME = "tmdb-sync-changes"
BACKFILL_DETAILS_FLOW_NAME = "tmdb-backfill-details"


class Partition(NamedTuple):
    country: str
    year_from: int
    year_to: int


# Helpers ---------------------------------------------------------------------


def _plan_partitions(filters: DiscoverFilters) -> list[Partition]:
    return [
        Partition(country, start, min(start + YEARS_PER_PARTITION - 1, filters.year_to))
        for country in filters.resolved_countries()
        for start in range(filters.year_from, filters.year_to + 1, YEARS_PER_PARTITION)
    ]


def _sync_date_range(
    client: TmdbApiClient,
    filters: DiscoverFilters,
    country: str,
    start: datetime.date,
    end: datetime.date,
    logger: logging.Logger | logging.LoggerAdapter,
) -> int:
    """
    Syncs every film matching the filters in [start, end]. TMDB only serves
    the first 10,000 results of a query, so larger ranges are halved until
    each piece fits.
    """

    params = filters.to_params(country=country, date_gte=start, date_lte=end)
    first = client.discover_page(params)
    total_results = first.get("total_results") or 0

    if total_results == 0:
        return 0

    if total_results > MAX_RESULTS:
        if start < end:
            middle = start + (end - start) // 2
            return _sync_date_range(
                client, filters, country, start, middle, logger
            ) + _sync_date_range(
                client,
                filters,
                country,
                middle + datetime.timedelta(days=1),
                end,
                logger,
            )

        logger.warning(
            f"{country} {start}: {total_results} films on one day; only the "
            f"first {MAX_RESULTS} can be synced."
        )

    synced = upsert_films(parse_films(first["results"]))
    total_pages = min(first.get("total_pages") or 1, MAX_PAGES)
    for page in range(2, total_pages + 1):
        response = client.discover_page(params, page=page)
        synced += upsert_films(parse_films(response["results"]))

    logger.info(f"{country} {start} → {end}: synced {synced} films")
    return synced


def _today() -> datetime.date:
    return datetime.datetime.now(datetime.UTC).date()


def _last_synced_changes_date() -> datetime.date | None:
    """
    The latest date covered by a completed `sync_changes` run, read from
    Prefect's run history: a run's `end_date` parameter, or failing that the
    UTC date it started. Taking the max over recent runs means a manual
    backfill of an older window doesn't rewind the cursor.
    """

    with get_client(sync_client=True) as client:
        runs = client.read_flow_runs(
            flow_filter=FlowFilter(name=FlowFilterName(any_=[SYNC_CHANGES_FLOW_NAME])),
            flow_run_filter=FlowRunFilter(
                state=FlowRunFilterState(
                    type=FlowRunFilterStateType(any_=[StateType.COMPLETED])
                )
            ),
            sort=FlowRunSort.START_TIME_DESC,
            limit=20,
        )

    covered = []
    for run in runs:
        end_date = (run.parameters or {}).get("end_date")
        if end_date:
            covered.append(datetime.date.fromisoformat(str(end_date)))
        elif run.start_time:
            covered.append(run.start_time.astimezone(datetime.UTC).date())

    return max(covered, default=None)


def _films_missing_details(min_votes: int, limit: int | None) -> list[int]:
    """TMDB IDs of films never synced from the detail endpoint, most-voted first."""

    from django.db.models import F

    from films.models import Film

    films = Film.objects.filter(details_synced_at__isnull=True, tmdb_id__isnull=False)
    if min_votes:
        films = films.filter(vote_count__gte=min_votes)
    ids = films.order_by(F("vote_count").desc(nulls_last=True), "pk").values_list(
        "tmdb_id", flat=True
    )
    return list(ids[:limit] if limit else ids)


def _raise_if_any_failed(futures: list[PrefectFuture], what: str) -> None:
    wait(futures)
    failed = [f for f in futures if not f.state.is_completed()]
    if failed:
        raise RuntimeError(f"{len(failed)} of {len(futures)} {what} failed.")


# Tasks -----------------------------------------------------------------------


@task(
    retries=3,
    retry_delay_seconds=30,
    task_run_name="discover {partition.country} {partition.year_from}-{partition.year_to}",
)
def sync_partition(filters: DiscoverFilters, partition: Partition) -> int:
    close_old_connections()
    try:
        return _sync_date_range(
            TmdbApiClient(),
            filters,
            partition.country,
            datetime.date(partition.year_from, 1, 1),
            datetime.date(partition.year_to, 12, 31),
            get_run_logger(),
        )
    finally:
        close_old_connections()


@task(retries=3, retry_delay_seconds=30)
def sync_genres() -> int:
    """Syncs TMDB's genre list, which films' `genre_ids` refer to."""

    genres = [TmdbGenre.model_validate(g) for g in TmdbApiClient().get_genres()]
    close_old_connections()
    try:
        return upsert_genres(genres)
    finally:
        close_old_connections()


@task(retries=3, retry_delay_seconds=30)
def collect_changed_ids(start: datetime.date, end: datetime.date) -> list[int]:
    ids: set[int] = set()
    window_start = start
    while window_start <= end:
        window_end = min(
            window_start + datetime.timedelta(days=MAX_CHANGES_WINDOW_DAYS - 1), end
        )
        ids.update(TmdbApiClient().get_changes(window_start, window_end))
        window_start = window_end + datetime.timedelta(days=1)

    return sorted(ids)


@task(retries=3, retry_delay_seconds=30)
def sync_film_details(tmdb_ids: list[int]) -> int:
    logger = get_run_logger()
    client = TmdbApiClient()

    results = []
    for tmdb_id in tmdb_ids:
        try:
            results.append(client.get_film_detail(tmdb_id))
        except HTTPError as e:
            # Deleted or merged films 404; anything else is worth a retry.
            if e.response is not None and e.response.status_code == 404:
                logger.debug(f"Film {tmdb_id} not found; skipping.")
                continue
            raise

    films = [
        film for film in parse_films(results, schema=TmdbFilmDetail) if not film.adult
    ]

    close_old_connections()
    try:
        return upsert_films(films)
    finally:
        close_old_connections()


# Flows -----------------------------------------------------------------------


@flow(
    name="tmdb-discover-films",
    task_runner=ThreadPoolTaskRunner(max_workers=MAX_WORKERS),
)
def discover_films(
    countries: list[str] | None = None,
    year_from: int = EARLIEST_YEAR,
    year_to: int | None = None,
    original_language: str | None = None,
    genres: list[int] | None = None,
) -> int:
    """
    Syncs films from TMDB's discover endpoint.

    Args:
        countries: ISO 3166-1 alpha-2 origin countries, e.g. ["GB", "FR"].
            Leave empty for every country.
        year_from: The first primary release year to sync.
        year_to: The last primary release year to sync. Defaults to this year.
        original_language: ISO 639-1 original language, e.g. "ko".
        genres: TMDB genre IDs; films must match all of them.
    """

    filters = DiscoverFilters(
        countries=countries,
        year_from=year_from,
        year_to=year_to or datetime.date.today().year,
        original_language=original_language,
        genres=genres,
    )
    sync_genres()
    partitions = _plan_partitions(filters)
    get_run_logger().info(f"Syncing {len(partitions)} partitions with {filters!r}")

    futures = [sync_partition.submit(filters, partition) for partition in partitions]
    _raise_if_any_failed(futures, "partitions")

    total = sum(f.result() for f in futures)
    get_run_logger().info(f"Synced {total} films.")
    return total


@flow(
    name=SYNC_CHANGES_FLOW_NAME,
    task_runner=ThreadPoolTaskRunner(max_workers=MAX_WORKERS),
)
def sync_changes(
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
) -> int:
    """
    Upserts every film TMDB reports as changed between start_date and
    end_date. By default it runs from the last date a completed run covered
    (per Prefect's run history), or yesterday if there is none, until today.
    A failed run doesn't count, so the next run picks up the missed days.
    """

    logger = get_run_logger()
    today = _today()

    end = end_date or today
    start = (
        start_date or _last_synced_changes_date() or today - datetime.timedelta(days=1)
    )
    if start > end:
        raise ValueError(f"start_date {start} is after end_date {end}.")

    sync_genres()
    ids = collect_changed_ids(start, end)
    logger.info(f"{len(ids)} films changed between {start} and {end}.")

    futures = [
        sync_film_details.submit(batch) for batch in chunked(ids, DETAIL_BATCH_SIZE)
    ]
    _raise_if_any_failed(futures, "detail batches")

    total = sum(f.result() for f in futures)
    logger.info(f"Synced {total} films.")
    return total


@flow(
    name=BACKFILL_DETAILS_FLOW_NAME,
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
    _raise_if_any_failed(futures, "detail batches")

    total = sum(f.result() for f in futures)
    logger.info(f"Synced details for {total} films.")
    return total
