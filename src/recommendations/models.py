from django.contrib.auth.models import User
from django.db import models
from django.db.models.functions import Now
from pgvector.django import HnswIndex, VectorField

from ext.django.db.models import TextChoices
from recommendations.embeddings import EMBEDDING_DIMENSIONS


class FilmEmbedding(models.Model):
    """
    A vector for a film's title, genres and synopsis, so that films can be
    compared by meaning. Kept apart from Film so the embedding model can be
    swapped and the table rebuilt without touching films.
    """

    film = models.OneToOneField(
        "films.Film",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="embedding",
    )
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS)
    source_hash = models.CharField(
        max_length=32,
        help_text=(
            "MD5 of the embedder name and the text that was embedded. A "
            "mismatch means the film (or the model) changed and it needs "
            "re-embedding."
        ),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            HnswIndex(
                name="film_embedding_hnsw",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            )
        ]

    def __str__(self):
        return f"Embedding for {self.film}"


class Recommendation(models.Model):
    """A film recommended to a user, ordered by `rank` (1 is best)."""

    class Strategy(TextChoices):
        """The recommender that produced a recommendation."""

        CONTENT = "content", "Similar to films you rated highly"
        PEOPLE = "people", "From people whose films you rate highly"
        GENRE = "genre", "Well rated in genres you like"
        POPULAR = "popular", "Popular with audiences"

    film = models.ForeignKey(
        "films.Film", on_delete=models.CASCADE, related_name="recommended_to"
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="recommendations"
    )
    rank = models.PositiveIntegerField(default=0)
    score = models.FloatField(
        default=0.0,
        help_text=(
            "For blended picks, the rank-fusion score; for fallback picks, "
            "the fallback recommender's own score."
        ),
    )
    strategy = models.CharField(
        max_length=50,
        choices=Strategy.get_choices,
        help_text="The recommender that produced it.",
    )
    reason = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())

    class Meta:
        unique_together = ("film", "user")
        ordering = ("user", "rank", "pk")

    def __str__(self):
        return f"{self.film} for {self.user.username}"
