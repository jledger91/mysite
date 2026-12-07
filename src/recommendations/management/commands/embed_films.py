from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Starts a run of the `embed-films` Prefect deployment, served by "
        "prefect-recommendations-worker. Follow it in the Prefect UI."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--no-refresh",
            action="store_true",
            help="Don't refresh recommendations afterwards.",
        )

    def handle(self, *args, **options) -> None:
        from prefect.deployments import run_deployment

        from recommendations.flows import EMBED_FILMS_DEPLOYMENT

        flow_run = run_deployment(
            EMBED_FILMS_DEPLOYMENT,
            parameters={"refresh": not options["no_refresh"]},
            # Return once the run is scheduled; the worker runs it.
            timeout=0,
        )
        self.stdout.write(f"Started flow run {flow_run.name} ({flow_run.id}).")
