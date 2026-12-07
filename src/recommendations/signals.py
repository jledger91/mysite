from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from reviews.models import Review


@receiver(post_save, sender=Review, dispatch_uid="refresh_on_review_save")
@receiver(post_delete, sender=Review, dispatch_uid="refresh_on_review_delete")
def refresh_on_review_change(sender, instance, **kwargs):
    """A new or changed rating changes the user's taste: refresh their list."""

    from recommendations.tasks import refresh_user_recommendations

    user_id = instance.user_id
    transaction.on_commit(lambda: refresh_user_recommendations.delay(user_id))
