"""
Celery tasks for recommendations: small, event-driven refreshes of users'
lists. Batch work (embedding films) is a Prefect flow, in `flows.py`.
"""

from celery import shared_task
from django.contrib.auth.models import User

from recommendations.engine import generate_recommendations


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
