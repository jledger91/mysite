from celery import chain, shared_task
from celery.result import AsyncResult
from django.contrib.auth.models import User

from recommendations.embeddings import embed_pending_films
from recommendations.engine import generate_recommendations


@shared_task(queue="embeddings")
def embed_films() -> int:
    """Embeds films that are new or have changed since they were embedded."""

    return embed_pending_films()


@shared_task
def refresh_user_recommendations(user_id: int) -> None:
    user = User.objects.filter(pk=user_id).first()
    if user is not None:
        generate_recommendations(user)


@shared_task
def refresh_all_recommendations() -> int:
    """Queues a refresh for every user who has reviewed a film."""

    user_ids = (
        User.objects.filter(review__isnull=False)
        .distinct()
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    count = 0
    for user_id in user_ids.iterator():
        refresh_user_recommendations.delay(user_id)
        count += 1
    return count


def queue_embedding(refresh: bool = False) -> AsyncResult:
    """
    Queues embedding on the embeddings worker and, if `refresh`, a refresh of
    everyone's lists once it has finished.
    """

    if refresh:
        return chain(embed_films.si(), refresh_all_recommendations.si()).delay()
    return embed_films.delay()


@shared_task
def nightly() -> None:
    """Embeds new and changed films, then refreshes everyone's lists."""

    queue_embedding(refresh=True)
