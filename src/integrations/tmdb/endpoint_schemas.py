from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

from django.db import transaction
from pydantic import BaseModel, ValidationError, field_validator, model_validator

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


class TmdbGenre(BaseModel):
    id: int
    name: str


class TmdbDiscoverFilm(BaseModel):
    id: int
    title: str
    original_title: str
    original_language: str
    release_date: date | None = None
    poster_path: str | None = None
    overview: str = ""
    genre_ids: list[int] = []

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
    # Detail responses give `genres: [{id, name}]` instead of `genre_ids`.
    genres: list[TmdbGenre] = []

    @model_validator(mode="after")
    def fill_genre_ids(self):
        if self.genres and not self.genre_ids:
            self.genre_ids = [genre.id for genre in self.genres]
        return self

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


def upsert_genres(genres: Iterable[TmdbGenre]) -> int:
    """Inserts new genres and renames existing ones, keyed on `tmdb_id`."""

    from films.models import Genre

    by_id = {genre.id: genre for genre in genres}
    Genre.objects.bulk_create(
        [Genre(tmdb_id=genre.id, name=genre.name) for genre in by_id.values()],
        update_conflicts=True,
        unique_fields=["tmdb_id"],
        update_fields=["name"],
    )
    return len(by_id)


def _set_film_genres(film_pks: dict[int, int], films: Iterable[TmdbDiscoverFilm]):
    """
    Replaces each film's genres with TMDB's. Genre IDs that aren't in the
    Genre table yet are skipped, so sync the genre list first.
    """

    from films.models import Film, Genre

    films = list(films)
    genre_pks = dict(
        Genre.objects.filter(
            tmdb_id__in={i for film in films for i in film.genre_ids}
        ).values_list("tmdb_id", "pk")
    )

    FilmGenre = Film.genres.through
    FilmGenre.objects.filter(film_id__in=film_pks.values()).delete()
    FilmGenre.objects.bulk_create(
        [
            FilmGenre(film_id=film_pks[film.id], genre_id=genre_pks[genre_id])
            for film in films
            for genre_id in dict.fromkeys(film.genre_ids)
            if genre_id in genre_pks
        ]
    )


@transaction.atomic
def upsert_films(films: list[TmdbDiscoverFilm]) -> int:
    """
    Inserts new films and refreshes existing ones, keyed on `tmdb_id`,
    along with their genres.
    """

    from films.models import Film

    if not films:
        return 0

    # Deduplicate: Postgres rejects ON CONFLICT DO UPDATE touching a row twice.
    by_id = {film.id: film for film in films}

    update_fields = list(UPSERT_FIELDS)
    if all(isinstance(film, TmdbFilmDetail) for film in by_id.values()):
        update_fields.append("duration")

    upsert_genres(
        genre
        for film in by_id.values()
        if isinstance(film, TmdbFilmDetail)
        for genre in film.genres
    )

    # With `update_conflicts`, Postgres returns the pk of every row, new or not.
    upserted = Film.objects.bulk_create(
        [
            Film(tmdb_id=film.id, **film.to_django_model_defaults())
            for film in by_id.values()
        ],
        update_conflicts=True,
        unique_fields=["tmdb_id"],
        update_fields=update_fields,
    )
    _set_film_genres({film.tmdb_id: film.pk for film in upserted}, by_id.values())

    return len(by_id)
