"""The Prefect tasks the TMDB flows are built from."""

from __future__ import annotations

import datetime
from typing import NamedTuple

from prefect import get_run_logger, task
from requests import HTTPError

from ext.django.db.connections import fresh_connections
from integrations.tmdb.api_clients import MAX_CHANGES_WINDOW_DAYS, TmdbApiClient
from integrations.tmdb.endpoint_schemas import (
    TmdbDiscoverFilm,
    TmdbFilmDetail,
    TmdbGenre,
    parse_films,
)
from integrations.tmdb.filters import DiscoverFilters
from integrations.tmdb.upserts import upsert_films, upsert_genres

# How many tasks a flow runs at once. TMDB requests are rate-limited per
# process (see `rate_limiter`), so more only helps up to that limit:
# discover reaches it with 8, detail syncs (slower to save) need more.
MAX_WORKERS = 16

# Films per `sync_film_details` task.
DETAIL_BATCH_SIZE = 100


def _log_synced(films: list[TmdbDiscoverFilm]) -> None:
    """Logs the title and year of each film synced, one per line."""

    unique = {film.id: film for film in films}.values()
    lines = [
        f"{film.title} ({film.release_date.year})" if film.release_date else film.title
        for film in unique
    ]
    get_run_logger().info("\n".join([f"Synced {len(lines)} films:", *lines]))


@task(retries=3, retry_delay_seconds=30)
def sync_genres() -> int:
    """Syncs TMDB's genre list, which films' `genre_ids` refer to."""

    genres = [TmdbGenre.model_validate(g) for g in TmdbApiClient().get_genres()]
    with fresh_connections():
        return upsert_genres(genres)


# Discover --------------------------------------------------------------------


class DateWindow(NamedTuple):
    """Films from one origin country released between two dates, inclusive."""

    country: str
    start: datetime.date
    end: datetime.date


class WindowCount(NamedTuple):
    window: DateWindow
    total_results: int
    total_pages: int


@task(
    retries=3,
    retry_delay_seconds=30,
    task_run_name="count {window.country} {window.start} → {window.end}",
)
def count_films(filters: DiscoverFilters, window: DateWindow) -> WindowCount:
    params = filters.to_params(
        country=window.country, date_gte=window.start, date_lte=window.end
    )
    first = TmdbApiClient().discover_page(params)
    return WindowCount(
        window, first.get("total_results") or 0, first.get("total_pages") or 0
    )


@task(
    retries=3,
    retry_delay_seconds=30,
    task_run_name=(
        "discover {window.country} {window.start} → {window.end} "
        "pages {first_page}-{last_page}"
    ),
)
def sync_pages(
    filters: DiscoverFilters, window: DateWindow, first_page: int, last_page: int
) -> int:
    client = TmdbApiClient()
    params = filters.to_params(
        country=window.country, date_gte=window.start, date_lte=window.end
    )
    films = [
        film
        for page in range(first_page, last_page + 1)
        for film in parse_films(client.discover_page(params, page=page)["results"])
    ]
    with fresh_connections():
        synced = upsert_films(films)

    _log_synced(films)
    return synced


# Changes and details ---------------------------------------------------------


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

    with fresh_connections():
        synced = upsert_films(films)

    _log_synced(films)
    return synced
