from celery import shared_task
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from integrations.letterboxd.exports import LetterboxdRating
from integrations.letterboxd.importers import import_ratings
from integrations.letterboxd.models import LetterboxdImport
from recommendations.services import queue_refresh


def queue_letterboxd_import(
    user: User, ratings: list[LetterboxdRating], job: LetterboxdImport | None = None
) -> LetterboxdImport:
    """Saves an import of the ratings for the user and queues it to run."""

    job = job or LetterboxdImport(user=user)
    job.user = user
    job.ratings = [rating.model_dump() for rating in ratings]
    job.save()
    transaction.on_commit(lambda: run_letterboxd_import.delay(job.pk))
    return job


@shared_task
def run_letterboxd_import(import_id: int) -> None:
    job = LetterboxdImport.objects.select_related("user").get(pk=import_id)
    job.status = LetterboxdImport.Status.RUNNING
    job.save(update_fields=["status"])

    try:
        ratings = [LetterboxdRating.model_validate(r) for r in job.ratings]
        result = import_ratings(job.user, ratings)
    except Exception as e:
        job.status = LetterboxdImport.Status.FAILED
        job.error = str(e)
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error", "completed_at"])
        raise

    job.status = LetterboxdImport.Status.COMPLETED
    job.imported_count = result.imported
    job.skipped_count = result.skipped
    job.unmatched = result.unmatched
    job.completed_at = timezone.now()
    job.save()

    # Once for the whole import, not per review.
    if result.imported:
        queue_refresh(job.user_id)
