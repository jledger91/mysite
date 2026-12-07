"""
Matches Letterboxd ratings to films. The export has no TMDB IDs, only a
name and year, so films are matched on title (or original title), ignoring
case, and release year.
"""

from __future__ import annotations

from collections import defaultdict

from django.db.models import Q
from django.db.models.functions import Lower

from films.models import Film
from integrations.letterboxd.exports import LetterboxdRating

# Release years can differ by a year between Letterboxd and TMDB, e.g. a
# festival premiere in December and a release in January.
YEAR_TOLERANCE = 1


def match_films(ratings: list[LetterboxdRating]) -> list[Film | None]:
    """Returns the matching film for each rating, or None."""

    names = {rating.name.lower() for rating in ratings}
    films = (
        Film.objects.annotate(
            lower_title=Lower("title"), lower_original_title=Lower("original_title")
        )
        .filter(Q(lower_title__in=names) | Q(lower_original_title__in=names))
        .only("pk", "title", "original_title", "release_date", "vote_count")
    )

    by_name: dict[str, list[Film]] = defaultdict(list)
    for film in films:
        for name in {film.lower_title, film.lower_original_title} & names:
            by_name[name].append(film)

    return [_best_match(rating, by_name[rating.name.lower()]) for rating in ratings]


def _best_match(rating: LetterboxdRating, films: list[Film]) -> Film | None:
    """
    The most-voted film released in the rating's year, or failing that
    within a year of it. A same-titled film from another decade (a remake,
    say) isn't a match.
    """

    if rating.year is not None:
        for tolerance in range(YEAR_TOLERANCE + 1):
            close = [
                film
                for film in films
                if film.release_date
                and abs(film.release_date.year - rating.year) == tolerance
            ]
            if close:
                return _most_voted(close)
        return None

    return _most_voted(films) if films else None


def _most_voted(films: list[Film]) -> Film:
    return max(films, key=lambda film: (film.vote_count or 0, -film.pk))
