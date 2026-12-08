from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Starts a run of the `recommendations-embed-films` Prefect deployment, run by "
        "prefect-worker-recommendations. Follow it in the Prefect UI."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--no-refresh",
            action="store_true",
            help="Don't refresh recommendations afterwards.",
        )

    def handle(self, *args, **options) -> None:
        from prefect.deployments import run_deployment

        from recommendations.flows import embed_films

        # prefect-django names each deployment after its flow.
        flow_run = run_deployment(
            f"{embed_films.name}/{embed_films.name}",
            parameters={"refresh": not options["no_refresh"]},
            # Return once the run is scheduled; the worker runs it.
            timeout=0,
        )
        self.stdout.write(f"Started flow run {flow_run.name} ({flow_run.id}).")
