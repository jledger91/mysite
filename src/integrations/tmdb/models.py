from django.db import models


class TmdbSyncState(models.Model):
    """A named cursor for incremental TMDB syncs, e.g. the `/movie/changes` sync."""

    CHANGES = "changes"

    key = models.CharField(unique=True, max_length=255)
    last_synced_date = models.DateField()

    def __str__(self):
        return f"{self.key}: {self.last_synced_date}"
