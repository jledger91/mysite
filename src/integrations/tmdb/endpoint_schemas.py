from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

from pydantic import BaseModel, ValidationError, field_validator

UPSERT_FIELDS = [
    "title",
    "original_title",
    "release_date",
    "synopsis",
    "poster",
    "has_synced_with_tmdb",
    "popularity",
    "vote_average",
    "vote_count",
]


class TmdbDiscoverFilm(BaseModel):
    id: int
    title: str
    original_title: str
    original_language: str
    release_date: date | None = None
    poster_path: str | None = None
    overview: str = ""

    popularity: float | None = None
    vote_average: float | None = None
    vote_count: int | None = None

    @field_validator("release_date", mode="before")
    @classmethod
    def coerce_release_date(cls, value):
        if isinstance(value, str):
            try:
                return date.fromisoformat(value)
            except ValueError:
                return None

        return value

    def to_django_model_defaults(self) -> dict[str, Any]:
        return {
            "title": self.title[:200],
            "original_title": self.original_title[:200],
            "release_date": self.release_date,
            "synopsis": self.overview,
            "poster": self.poster_path,
            "has_synced_with_tmdb": True,
            "popularity": self.popularity,
            "vote_average": self.vote_average,
            "vote_count": self.vote_count,
        }


class TmdbFilmDetail(TmdbDiscoverFilm):
    adult: bool = False
    runtime: int | None = None

    def to_django_model_defaults(self) -> dict[str, Any]:
        return {
            **super().to_django_model_defaults(),
            "duration": timedelta(minutes=self.runtime) if self.runtime else None,
        }


def parse_films(
    results: Iterable[dict[str, Any]], schema: type[TmdbDiscoverFilm] = TmdbDiscoverFilm
) -> list[TmdbDiscoverFilm]:
    """Parses raw TMDB results, skipping any that fail validation."""

    films = []
    for result in results:
        try:
            films.append(schema.model_validate(result))
        except ValidationError:
            continue
    return films


def upsert_films(films: list[TmdbDiscoverFilm]) -> int:
    """Inserts new films and refreshes existing ones, keyed on `tmdb_id`."""

    from films.models import Film

    if not films:
        return 0

    # Deduplicate: Postgres rejects ON CONFLICT DO UPDATE touching a row twice.
    by_id = {film.id: film for film in films}

    update_fields = list(UPSERT_FIELDS)
    if all(isinstance(film, TmdbFilmDetail) for film in by_id.values()):
        update_fields.append("duration")

    Film.objects.bulk_create(
        [
            Film(tmdb_id=film.id, **film.to_django_model_defaults())
            for film in by_id.values()
        ],
        update_conflicts=True,
        unique_fields=["tmdb_id"],
        update_fields=update_fields,
    )
    return len(by_id)
