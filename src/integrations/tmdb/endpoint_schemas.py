"""
Pydantic schemas for TMDB responses, and turning them into what the
database stores. Writing them is `upserts`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable

from django.utils import timezone
from pydantic import BaseModel, ValidationError, field_validator, model_validator

from films.models import Credit

# Credits ---------------------------------------------------------------------

# Top-billed actors kept per film.
MAX_CAST = 20

# TMDB's crew jobs that map onto a Credit.Role; other jobs aren't stored.
CREW_JOB_ROLES = {
    "Director": Credit.Role.DIRECTOR,
    "Screenplay": Credit.Role.WRITER,
    "Writer": Credit.Role.WRITER,
    "Story": Credit.Role.WRITER,
    "Novel": Credit.Role.WRITER,
    "Author": Credit.Role.WRITER,
    "Producer": Credit.Role.PRODUCER,
    "Original Music Composer": Credit.Role.COMPOSER,
    "Music": Credit.Role.COMPOSER,
    "Director of Photography": Credit.Role.CINEMATOGRAPHER,
    "Editor": Credit.Role.EDITOR,
}


class TmdbPerson(BaseModel):
    id: int
    name: str
    profile_path: str | None = None
    popularity: float | None = None


class TmdbCastCredit(TmdbPerson):
    character: str = ""
    order: int | None = None

    @field_validator("character", mode="before")
    @classmethod
    def null_character_is_blank(cls, value):
        return value or ""


class TmdbCrewCredit(TmdbPerson):
    job: str


class TmdbCredits(BaseModel):
    cast: list[TmdbCastCredit] = []
    crew: list[TmdbCrewCredit] = []


@dataclass
class FilmCredit:
    """One person's credit in one role, after collapsing TMDB's duplicates."""

    person: TmdbPerson
    role: Credit.Role
    character: str = ""
    billing_order: int | None = None


def collapse_credits(credits: TmdbCredits) -> list[FilmCredit]:
    """
    Picks the credits to store: the top `MAX_CAST` billed actors and crew in
    the jobs `CREW_JOB_ROLES` maps, one credit per person and role. An actor
    playing several characters becomes one credit, "A / B"; a writer credited
    for both Screenplay and Story becomes one writer credit.
    """

    merged: dict[tuple[int, Credit.Role], FilmCredit] = {}

    cast = sorted(
        credits.cast,
        key=lambda c: (c.order is None, c.order if c.order is not None else 0),
    )
    for credit in cast:
        key = (credit.id, Credit.Role.ACTOR)
        if key not in merged:
            if len(merged) == MAX_CAST:
                continue
            merged[key] = FilmCredit(
                person=credit, role=Credit.Role.ACTOR, billing_order=credit.order
            )
        existing = merged[key]
        characters = [c for c in existing.character.split(" / ") if c]
        if credit.character and credit.character not in characters:
            existing.character = " / ".join([*characters, credit.character])

    for credit in credits.crew:
        role = CREW_JOB_ROLES.get(credit.job)
        if role is not None:
            merged.setdefault((credit.id, role), FilmCredit(person=credit, role=role))

    return list(merged.values())


# Films -----------------------------------------------------------------------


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
            "poster_url": self.poster_path,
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
    # Present when requested with `append_to_response=credits`.
    credits: TmdbCredits = TmdbCredits()

    @model_validator(mode="after")
    def fill_genre_ids(self):
        if self.genres and not self.genre_ids:
            self.genre_ids = [genre.id for genre in self.genres]
        return self

    def to_django_model_defaults(self) -> dict[str, Any]:
        return {
            **super().to_django_model_defaults(),
            "duration": timedelta(minutes=self.runtime) if self.runtime else None,
            "details_synced_at": timezone.now(),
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
