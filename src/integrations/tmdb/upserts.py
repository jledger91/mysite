"""
Writes TMDB films, genres, people and credits to the database, keyed on
their TMDB IDs. The response schemas these take are in `endpoint_schemas`.
"""

from __future__ import annotations

from typing import Iterable

from django.db import transaction

from films.models import Credit, Film, Genre
from integrations.tmdb.endpoint_schemas import (
    TmdbDiscoverFilm,
    TmdbFilmDetail,
    TmdbGenre,
    TmdbPerson,
    collapse_credits,
)
from people.models import Person

# Film fields refreshed on every upsert; detail results add `duration` and
# `details_synced_at`.
UPSERT_FIELDS = [
    "title",
    "original_title",
    "release_date",
    "synopsis",
    "poster_url",
    "has_synced_with_tmdb",
    "popularity",
    "vote_average",
    "vote_count",
]


def _sorted_by_id[T: TmdbGenre | TmdbPerson | TmdbDiscoverFilm](
    items: Iterable[T],
) -> list[T]:
    """
    Deduplicates items by TMDB ID, sorted by it. Postgres rejects an upsert
    that touches a row twice, and upserting rows in the same order in every
    transaction means concurrent upserts wait for each other's row locks
    rather than deadlocking.
    """

    by_id = {item.id: item for item in items}
    return [by_id[i] for i in sorted(by_id)]


def upsert_genres(genres: Iterable[TmdbGenre], *, rename: bool = True) -> int:
    """
    Inserts new genres and, unless `rename` is false, renames existing ones,
    keyed on `tmdb_id`. Renaming locks every existing row it touches until
    the transaction commits, so concurrent film upserts, which all touch the
    same few genres, only insert the new ones and leave renaming to
    `sync_genres`.
    """

    genres = _sorted_by_id(genres)
    rows = [Genre(tmdb_id=genre.id, name=genre.name) for genre in genres]
    if rename:
        Genre.objects.bulk_create(
            rows,
            update_conflicts=True,
            unique_fields=["tmdb_id"],
            update_fields=["name"],
        )
    else:
        Genre.objects.bulk_create(rows, ignore_conflicts=True)
    return len(genres)


def _set_film_genres(film_pks: dict[int, int], films: Iterable[TmdbDiscoverFilm]):
    """
    Replaces each film's genres with TMDB's. Genre IDs that aren't in the
    Genre table yet are skipped, so sync the genre list first.
    """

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


def upsert_people(people: Iterable[TmdbPerson]) -> dict[int, int]:
    """
    Inserts new people and refreshes existing ones, keyed on `tmdb_id`.
    Returns each person's pk by TMDB ID.
    """

    upserted = Person.objects.bulk_create(
        [
            Person(
                tmdb_id=person.id,
                name=person.name[:200],
                profile=person.profile_path,
                popularity=person.popularity,
            )
            for person in _sorted_by_id(people)
        ],
        update_conflicts=True,
        unique_fields=["tmdb_id"],
        update_fields=["name", "profile", "popularity"],
    )
    return {person.tmdb_id: person.pk for person in upserted}


def _set_film_credits(film_pks: dict[int, int], films: Iterable[TmdbFilmDetail]):
    """Replaces each film's credits with TMDB's."""

    credits_by_film = {film.id: collapse_credits(film.credits) for film in films}
    person_pks = upsert_people(
        credit.person for credits in credits_by_film.values() for credit in credits
    )

    Credit.objects.filter(
        film_id__in=[film_pks[tmdb_id] for tmdb_id in credits_by_film]
    ).delete()
    Credit.objects.bulk_create(
        [
            Credit(
                film_id=film_pks[tmdb_id],
                person_id=person_pks[credit.person.id],
                role=credit.role,
                character=credit.character[:300],
                billing_order=credit.billing_order,
            )
            for tmdb_id, credits in credits_by_film.items()
            for credit in credits
        ]
    )


@transaction.atomic
def upsert_films(films: list[TmdbDiscoverFilm]) -> int:
    """
    Inserts new films and refreshes existing ones, keyed on `tmdb_id`,
    along with their genres and, for detail results, their credits.
    """

    if not films:
        return 0

    films = _sorted_by_id(films)

    update_fields = list(UPSERT_FIELDS)
    if all(isinstance(film, TmdbFilmDetail) for film in films):
        update_fields += ["duration", "details_synced_at"]

    upsert_genres(
        (
            genre
            for film in films
            if isinstance(film, TmdbFilmDetail)
            for genre in film.genres
        ),
        rename=False,
    )

    # With `update_conflicts`, Postgres returns the pk of every row, new or not.
    upserted = Film.objects.bulk_create(
        [Film(tmdb_id=film.id, **film.to_django_model_defaults()) for film in films],
        update_conflicts=True,
        unique_fields=["tmdb_id"],
        update_fields=update_fields,
    )
    film_pks = {film.tmdb_id: film.pk for film in upserted}
    _set_film_genres(film_pks, films)
    _set_film_credits(
        film_pks, [film for film in films if isinstance(film, TmdbFilmDetail)]
    )

    return len(films)
