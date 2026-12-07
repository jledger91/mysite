from django.db import models


class Person(models.Model):
    """Someone who works on films: an actor, director, writer and so on."""

    name = models.CharField(max_length=200)
    profile = models.ImageField(upload_to="profiles/", null=True, blank=True)
    tmdb_id = models.IntegerField(unique=True, null=True, blank=True)
    popularity = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ("name", "pk")
        verbose_name_plural = "people"

    def __str__(self):
        return self.name
