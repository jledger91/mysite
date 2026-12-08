from __future__ import annotations

import datetime
import logging
from typing import TYPE_CHECKING

from django.core.management.base import BaseCommand, CommandError

if TYPE_CHECKING:
    from django.core.management import CommandParser

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Syncs films from TMDB by running a Prefect flow in this process. "
        "Runs are reported to the Prefect server when PREFECT_API_URL is set."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--clear-films",
            action="store_true",
            help="Deletes all existing films before syncing.",
        )
        subparsers = parser.add_subparsers(dest="mode", required=True)

        discover = subparsers.add_parser(
            "discover", help="Sync films matching filters via /discover/movie."
        )
        discover.add_argument(
            "--country",
            action="append",
            dest="countries",
            help="ISO 3166-1 alpha-2 origin country. Repeatable. Default: all.",
        )
        discover.add_argument("--year-from", type=int, help="First release year.")
        discover.add_argument("--year-to", type=int, help="Last release year.")
        discover.add_argument(
            "--language", dest="original_language", help="ISO 639-1 language."
        )
        discover.add_argument(
            "--genre",
            action="append",
            dest="genres",
            type=int,
            help="TMDB genre ID. Repeatable; films must match all.",
        )

        changes = subparsers.add_parser(
            "changes", help="Sync films changed on TMDB via /movie/changes."
        )
        changes.add_argument("--start-date", type=datetime.date.fromisoformat)
        changes.add_argument("--end-date", type=datetime.date.fromisoformat)

        details = subparsers.add_parser(
            "details",
            help="Fetch runtime, genres and credits for films missing them.",
        )
        details.add_argument(
            "--min-votes", type=int, default=0, help="Only films with this many votes."
        )
        details.add_argument("--limit", type=int, help="At most this many films.")

    def handle(self, *args, **options) -> None:
        from integrations.tmdb.flows.backfill_details import backfill_details
        from integrations.tmdb.flows.discover_films import discover_films
        from integrations.tmdb.flows.sync_changes import sync_changes

        if options["clear_films"]:
            from films.models import Film

            Film.objects.all().delete()
            logger.info("Cleared all films from the database.")

        try:
            if options["mode"] == "discover":
                kwargs = {
                    key: options[key]
                    for key in (
                        "countries",
                        "year_from",
                        "year_to",
                        "original_language",
                        "genres",
                    )
                    if options[key] is not None
                }
                total = discover_films(**kwargs)
            elif options["mode"] == "details":
                total = backfill_details(
                    min_votes=options["min_votes"], limit=options["limit"]
                )
            else:
                total = sync_changes(
                    start_date=options["start_date"], end_date=options["end_date"]
                )
        except ValueError as e:
            raise CommandError(str(e)) from e

        self.stdout.write(self.style.SUCCESS(f"Synced {total} films."))
