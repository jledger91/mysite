from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from ext.django.db.models import TextChoices
from films.querysets import FilmQuerySet

# Titles use the `simple` config, so names aren't stemmed and stop words like
# "It" or "Us" still match; the synopsis uses `english` for stemming.
SEARCH_VECTOR = (
    SearchVector("title", config="simple", weight="A")
    + SearchVector("original_title", config="simple", weight="A")
    + SearchVector("synopsis", config="english", weight="C")
)


class Film(models.Model):
    """A model for a film."""

    class Rating(TextChoices):
        """BBFC age ratings."""

        U = "U", _("U")
        PG = "PG", _("PG")
        TWELVE = "12", _("12")
        TWELVE_A = "12A", _("12A")
        FIFTEEN = "15", _("15")
        EIGHTEEN = "18", _("18")

    title = models.CharField(max_length=200, null=False)
    original_title = models.CharField(max_length=200, null=True, blank=True)
    poster = models.ImageField(upload_to="posters/", null=True, blank=True)
    release_date = models.DateField(null=True, blank=True)
    duration = models.DurationField(null=True, blank=True)
    synopsis = models.TextField(null=True, blank=True)
    rating = models.CharField(
        choices=Rating.get_choices,
        null=True,
        blank=True,
        max_length=3,
    )
    tmdb_id = models.IntegerField(
        unique=True,
        db_index=True,
        null=True,
        blank=True,
    )
    genres = models.ManyToManyField("films.Genre", related_name="films", blank=True)
    people = models.ManyToManyField(
        "people.Person", through="films.Credit", related_name="films", blank=True
    )
    has_synced_with_tmdb = models.BooleanField(default=False, db_default=False)
    details_synced_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When TMDB's details (runtime, genres, credits) were last synced.",
    )
    popularity = models.FloatField(null=True, blank=True)
    vote_average = models.FloatField(null=True, blank=True)
    vote_count = models.PositiveIntegerField(null=True, blank=True)
    search_vector = models.GeneratedField(
        expression=SEARCH_VECTOR,
        output_field=SearchVectorField(),
        db_persist=True,
    )

    objects = FilmQuerySet.as_manager()

    class Meta:
        indexes = [
            GinIndex(fields=["search_vector"], name="film_search_vector_gin"),
            GinIndex(
                fields=["title"],
                name="film_title_trgm_gin",
                opclasses=["gin_trgm_ops"],
            ),
            # Letterboxd imports match films on title, ignoring case.
            models.Index(Lower("title"), name="film_title_lower"),
            models.Index(Lower("original_title"), name="film_original_title_lower"),
            # The films endpoint's default order, so a page reads from it.
            models.Index(
                models.F("release_date").desc(), "title", name="film_newest_first"
            ),
        ]

    def __str__(self):
        """
        Returns the film's title and release date when called as a
        string.
        """

        if self.release_date is None:
            return self.title

        return f"{self.title} ({self.release_date.year})"
