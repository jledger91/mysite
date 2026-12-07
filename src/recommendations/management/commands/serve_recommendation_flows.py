from django.core.management.base import BaseCommand

# The TMDB flows that add or change films. Named, not imported: embedding
# reacts to their runs finishing, but the two don't depend on each other.
TMDB_SYNC_FLOW_NAMES = [
    "tmdb-sync-changes",
    "tmdb-discover-films",
    "tmdb-backfill-details",
]


def build_deployments() -> list:
    from prefect.events import DeploymentEventTrigger

    from recommendations.flows import embed_films

    return [
        embed_films.to_deployment(
            name="embed-films",
            description=(
                "Embed films that are new or have changed, then refresh "
                "recommendations. Runs after each TMDB sync."
            ),
            # Syncs finishing close together queue runs, not race them.
            concurrency_limit=1,
            triggers=[
                DeploymentEventTrigger(
                    name="After a TMDB sync",
                    expect={"prefect.flow-run.Completed"},
                    match_related={
                        "prefect.resource.role": "flow",
                        "prefect.resource.name": TMDB_SYNC_FLOW_NAMES,
                    },
                )
            ],
        ),
    ]


class Command(BaseCommand):
    help = (
        "Serves the recommendation Prefect deployments: `embed-films`, which "
        "runs after each TMDB sync or on demand."
    )

    def handle(self, *args, **options) -> None:
        from prefect import serve

        serve(*build_deployments())
