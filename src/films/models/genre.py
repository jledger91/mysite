from django.db import models


class Genre(models.Model):
    """A film genre, as defined by TMDB's genre list."""

    tmdb_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name
