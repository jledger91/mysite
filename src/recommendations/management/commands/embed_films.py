from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Queues embedding of films that are new or have changed on the "
        "celery-embeddings worker. Follow its progress in that worker's logs."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--refresh",
            action="store_true",
            help="Then refresh every reviewer's recommendations.",
        )

    def handle(self, *args, **options) -> None:
        from recommendations.tasks import queue_embedding

        result = queue_embedding(refresh=options["refresh"])
        then = ", then a refresh of every reviewer's list" if options["refresh"] else ""
        self.stdout.write(f"Queued embedding{then} (task {result.id}).")
