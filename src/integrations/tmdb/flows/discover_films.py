"""
The `discover_films` flow: a parameterized backfill (countries, years,
language, genres) over `/discover/movie`.

TMDB only serves the first 10,000 results of a query, so the backfill starts
from one date window per country per decade, counts each, and halves any that
are too big until every piece fits. Counting and page fetches all run as
concurrent tasks.
"""

from __future__ import annotations

import datetime

from django.utils import timezone
from prefect import get_run_logger
from prefect.futures import PrefectFuture, as_completed
from prefect.task_runners import ThreadPoolTaskRunner
from prefect_django import flow

from ext.prefect.futures import sum_results
from integrations.tmdb.api_clients import MAX_PAGES, MAX_RESULTS
from integrations.tmdb.filters import EARLIEST_YEAR, DiscoverFilters
from integrations.tmdb.flows.tasks import (
    MAX_WORKERS,
    DateWindow,
    count_films,
    sync_genres,
    sync_pages,
)

YEARS_PER_WINDOW = 10
PAGES_PER_TASK = 25


def plan_windows(filters: DiscoverFilters) -> list[DateWindow]:
    """The starting windows for a backfill: one per country per decade."""

    return [
        DateWindow(
            country,
            datetime.date(year, 1, 1),
            datetime.date(min(year + YEARS_PER_WINDOW - 1, filters.year_to), 12, 31),
        )
        for country in filters.resolved_countries()
        for year in range(filters.year_from, filters.year_to + 1, YEARS_PER_WINDOW)
    ]


def halve(window: DateWindow) -> tuple[DateWindow, DateWindow]:
    middle = window.start + (window.end - window.start) // 2
    return (
        window._replace(end=middle),
        window._replace(start=middle + datetime.timedelta(days=1)),
    )


def page_chunks(total_pages: int) -> list[tuple[int, int]]:
    """Splits pages 1 to total_pages into inclusive (first, last) ranges."""

    return [
        (first, min(first + PAGES_PER_TASK - 1, total_pages))
        for first in range(1, total_pages + 1, PAGES_PER_TASK)
    ]


def _discover_windows(filters: DiscoverFilters, windows: list[DateWindow]) -> int:
    """
    Syncs every film matching the filters in the given windows, halving
    windows over the result cap.

    Splitting is driven from here rather than by tasks submitting tasks: a
    task that waits on its own subtasks holds a worker thread, so enough of
    them would deadlock the pool.
    """

    logger = get_run_logger()
    page_futures: list[PrefectFuture[int]] = []
    failed_counts = 0
    count_futures = [count_films.submit(filters, w) for w in windows]

    while count_futures:
        next_counts = []
        for future in as_completed(count_futures):
            # `future.state` can still read Pending here, so go by `result()`.
            try:
                window, total_results, total_pages = future.result()
            except Exception:
                # The task has logged its own error; fail the flow at the end.
                failed_counts += 1
                continue

            if total_results == 0:
                continue

            if total_results > MAX_RESULTS:
                if window.start < window.end:
                    next_counts += [
                        count_films.submit(filters, half) for half in halve(window)
                    ]
                    continue

                logger.warning(
                    f"{window.country} {window.start}: {total_results} films on "
                    f"one day; only the first {MAX_RESULTS} can be synced."
                )

            page_futures += [
                sync_pages.submit(filters, window, first, last)
                for first, last in page_chunks(min(total_pages, MAX_PAGES))
            ]
        count_futures = next_counts

    total = sum_results(page_futures, "page batches")
    if failed_counts:
        raise RuntimeError(f"{failed_counts} date windows failed to count.")
    return total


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
        year_to=year_to or timezone.now().year,
        original_language=original_language,
        genres=genres,
    )
    sync_genres()
    windows = plan_windows(filters)
    get_run_logger().info(f"Syncing {len(windows)} windows with {filters!r}")

    total = _discover_windows(filters, windows)
    get_run_logger().info(f"Synced {total} films.")
    return total
