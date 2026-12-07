"""
What to call when a user does something that changes their recommendations.
Callers call these explicitly (views, admin, imports) rather than relying on
model signals, so each write path shows its side effects.
"""

from django.db import transaction

from recommendations.models import Recommendation
from recommendations.tasks import refresh_user_recommendations


def queue_refresh(user_id: int) -> None:
    """
    Regenerates the user's recommendations on Celery once the current
    transaction commits. Call after a user's ratings change.
    """

    transaction.on_commit(lambda: refresh_user_recommendations.delay(user_id))


def film_watched(user_id: int, film_id: int) -> None:
    """
    A watched film is no longer worth recommending. Its recommendation goes
    at once, so it's never shown again, and a refresh fills the gap.
    """

    Recommendation.objects.filter(user_id=user_id, film_id=film_id).delete()
    queue_refresh(user_id)
