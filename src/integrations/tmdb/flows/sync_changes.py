"""
The `sync_changes` flow: a daily incremental sync over `/movie/changes`.
"""

from __future__ import annotations

import datetime

from django.utils import timezone
from more_itertools import chunked
from prefect import get_run_logger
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
from prefect.task_runners import ThreadPoolTaskRunner
from prefect_django import flow

from ext.prefect.futures import sum_results
from integrations.tmdb.flows.tasks import (
    DETAIL_BATCH_SIZE,
    MAX_WORKERS,
    collect_changed_ids,
    sync_film_details,
    sync_genres,
)


def _last_synced_date() -> datetime.date | None:
    """
    The latest date covered by a completed `sync_changes` run, read from
    Prefect's run history: a run's `end_date` parameter, or failing that the
    UTC date it started. Taking the max over recent runs means a manual
    backfill of an older window doesn't rewind the cursor.
    """

    with get_client(sync_client=True) as client:
        runs = client.read_flow_runs(
            flow_filter=FlowFilter(name=FlowFilterName(any_=[sync_changes.name])),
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


@flow(
    name="tmdb-sync-changes",
    task_runner=ThreadPoolTaskRunner(max_workers=MAX_WORKERS),
    deploy={"cron": "0 3 * * *"},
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
    current = timezone.now().date()

    end = end_date or current
    start = start_date or _last_synced_date() or current - datetime.timedelta(days=1)
    if start > end:
        raise ValueError(f"start_date {start} is after end_date {end}.")

    sync_genres()
    ids = collect_changed_ids(start, end)
    logger.info(f"{len(ids)} films changed between {start} and {end}.")

    futures = [
        sync_film_details.submit(batch) for batch in chunked(ids, DETAIL_BATCH_SIZE)
    ]
    total = sum_results(futures, "detail batches")
    logger.info(f"Synced {total} films.")
    return total
