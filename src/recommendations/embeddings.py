"""
Film embeddings: turning a film's text into a unit vector, so that films can
be compared by meaning rather than by shared words.

The embedder is chosen by `settings.RECOMMENDATIONS_EMBEDDER`. The default
runs a small sentence-transformers model locally on the CPU, which is free.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import TYPE_CHECKING, Iterable, Protocol

import numpy as np
from django.conf import settings
from django.contrib.postgres.aggregates import StringAgg
from django.db.models import (
    CharField,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    TextField,
    Value,
)
from django.db.models.functions import MD5, Cast, Coalesce, Concat, ExtractYear
from django.utils.module_loading import import_string

if TYPE_CHECKING:
    from films.models import Film

logger = logging.getLogger(__name__)

# all-MiniLM-L6-v2 produces 384-dimensional vectors.
EMBEDDING_DIMENSIONS = 384
EMBED_BATCH_SIZE = 256


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray:
        """Returns one L2-normalised row per text."""


class SentenceTransformerEmbedder:
    """Embeds text with a local sentence-transformers model."""

    def __init__(self, model_name: str | None = None):
        self.name = model_name or settings.RECOMMENDATIONS_EMBEDDING_MODEL
        self._model = None

    def embed(self, texts: list[str]) -> np.ndarray:
        if self._model is None:
            # Imported lazily: PyTorch is slow to import and only the
            # embedding flow needs it, not the web process.
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.name, device="cpu")

        return self._model.encode(
            texts, normalize_embeddings=True, convert_to_numpy=True
        )


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    return import_string(settings.RECOMMENDATIONS_EMBEDDER)()


# The embedded text ----------------------------------------------------------
#
# `film_document` builds the text in Python; `with_source_hash` hashes the same
# fields in SQL so stale embeddings can be found without loading every film.
# Keep the two in step.


def film_document(film: Film) -> str:
    """The text embedded for a film: its title, year, genres and synopsis."""

    title = film.title
    if film.release_date:
        title = f"{title} ({film.release_date.year})"

    parts = [title]
    genres = ", ".join(sorted(genre.name for genre in film.genres.all()))
    if genres:
        parts.append(f"Genres: {genres}.")
    parts.append(film.synopsis or "")

    return "\n".join(parts)


def with_source_hash(films: QuerySet[Film], embedder_name: str) -> QuerySet[Film]:
    """Annotates `source_hash`: what FilmEmbedding.source_hash should be."""

    from films.models import Film

    genre_names = (
        Film.genres.through.objects.filter(film_id=OuterRef("pk"))
        .values("film_id")
        .annotate(names=StringAgg("genre__name", ",", order_by="genre__name"))
        .values("names")
    )
    year = Cast(ExtractYear("release_date"), output_field=CharField())

    return films.annotate(
        source_hash=MD5(
            Concat(
                Value(embedder_name),
                Value("|"),
                F("title"),
                Value("|"),
                Coalesce(year, Value(""), output_field=TextField()),
                Value("|"),
                Coalesce(Subquery(genre_names), Value(""), output_field=TextField()),
                Value("|"),
                Coalesce(F("synopsis"), Value(""), output_field=TextField()),
                output_field=TextField(),
            )
        )
    )


def films_needing_embeddings(embedder_name: str) -> QuerySet[Film]:
    """
    Films with a synopsis whose embedding is missing or out of date. Films
    without a synopsis are skipped: a title alone says little about a film.
    """

    from films.models import Film

    return (
        with_source_hash(
            Film.objects.exclude(synopsis__isnull=True).exclude(synopsis=""),
            embedder_name,
        )
        .filter(Q(embedding__isnull=True) | ~Q(embedding__source_hash=F("source_hash")))
        .prefetch_related("genres")
        .order_by("pk")
    )


def embed_films(films: Iterable[Film], embedder: Embedder | None = None) -> int:
    """
    Embeds the films and saves their embeddings. Each film needs the
    `source_hash` annotation from `with_source_hash`.
    """

    from recommendations.models import FilmEmbedding

    embedder = embedder or get_embedder()
    films = list(films)
    if not films:
        return 0

    vectors = embedder.embed([film_document(film) for film in films])
    FilmEmbedding.objects.bulk_create(
        [
            FilmEmbedding(film=film, embedding=vector, source_hash=film.source_hash)
            for film, vector in zip(films, vectors)
        ],
        update_conflicts=True,
        unique_fields=["film"],
        update_fields=["embedding", "source_hash", "updated_at"],
    )
    return len(films)


def embed_pending_films(batch_size: int = EMBED_BATCH_SIZE) -> int:
    """
    Embeds every film that's new or has changed since it was last embedded,
    a batch at a time, and returns how many were embedded.
    """

    embedder = get_embedder()
    total = 0
    while embedded := embed_films(
        films_needing_embeddings(embedder.name)[:batch_size], embedder
    ):
        total += embedded
        logger.info("Embedded %d films so far.", total)

    return total
