from django.contrib.auth.models import User
from django.db import models

from ext.django.db.models import TextChoices


class LetterboxdImport(models.Model):
    """A user's upload of their Letterboxd ratings, imported as reviews."""

    class Status(TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="letterboxd_imports"
    )
    status = models.CharField(
        max_length=20, choices=Status.get_choices, default=Status.PENDING
    )
    ratings = models.JSONField(
        default=list,
        help_text="The ratings read from the upload: name, year and stars.",
    )
    imported_count = models.PositiveIntegerField(
        default=0, help_text="Ratings saved as new reviews."
    )
    skipped_count = models.PositiveIntegerField(
        default=0,
        help_text="Ratings of films the user had already reviewed here.",
    )
    unmatched = models.JSONField(
        default=list,
        help_text="Ratings no film matched, as name and year.",
    )
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self):
        return f"Letterboxd import for {self.user.username} ({self.status})"
