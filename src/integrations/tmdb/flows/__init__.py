"""
Prefect flows for syncing films from TMDB, one per module, named after it:

- `discover_films`: a parameterized backfill over `/discover/movie`.
- `sync_changes`: a daily incremental sync over `/movie/changes`.
- `backfill_details`: fetches details (runtime, genres, credits) for films
  that only came from discover.

Their tasks are in `tasks`.

Each flow registers itself with prefect-django when its module is imported,
as Celery tasks do, so every flow's module is imported here. Import a flow
from its own module (`from integrations.tmdb.flows.sync_changes import
sync_changes`). Deployments are registered by `manage.py deploy_flows` and
run by the worker on the `tmdb` work pool (`PREFECT_DJANGO` in settings).
The flows can also be run directly with `manage.py sync_with_tmdb`.
prefect-django also sets Django up when Prefect is imported.
"""

from integrations.tmdb.flows import backfill_details, discover_films, sync_changes

__all__ = ["backfill_details", "discover_films", "sync_changes"]
