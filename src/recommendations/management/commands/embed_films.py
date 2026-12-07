from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Embeds films that are new or have changed, in this process. The "
        "first run downloads the embedding model."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--refresh",
            action="store_true",
            help="Then queue a refresh of every reviewer's recommendations.",
        )

    def handle(self, *args, **options) -> None:
        from recommendations.embeddings import embed_pending_films
        from recommendations.tasks import refresh_all_recommendations

        self.stdout.write(f"Embedded {embed_pending_films()} films.")
        if options["refresh"]:
            count = refresh_all_recommendations()
            self.stdout.write(f"Queued refreshes for {count} users.")
