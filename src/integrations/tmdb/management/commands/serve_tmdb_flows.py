from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Serves the TMDB Prefect deployments: `discover` and `backfill` (run "
        "on demand with parameters) and `daily-changes` (scheduled)."
    )

    def handle(self, *args, **options) -> None:
        from prefect import serve

        from integrations.tmdb.flows import (
            backfill_details,
            discover_films,
            sync_changes,
        )

        serve(
            discover_films.to_deployment(
                name="discover",
                description="Backfill films by country, year range, language and genre.",
            ),
            backfill_details.to_deployment(
                name="backfill",
                description=(
                    "Fetch runtime, genres and credits for films that only came "
                    "from discover, most-voted first. Resumes where it left off."
                ),
            ),
            sync_changes.to_deployment(
                name="daily-changes",
                cron="0 3 * * *",
                description="Upsert films changed on TMDB since the last run.",
            ),
        )
