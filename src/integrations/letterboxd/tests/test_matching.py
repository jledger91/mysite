import datetime

import pytest

from films.tests.factories import FilmFactory
from integrations.letterboxd.exports import LetterboxdRating
from integrations.letterboxd.matching import match_films


def film(title, year, **kwargs):
    return FilmFactory(
        poster=None, title=title, release_date=datetime.date(year, 6, 1), **kwargs
    )


def match(name, year=None):
    (matched,) = match_films([LetterboxdRating(name=name, year=year, stars=4)])
    return matched


@pytest.mark.django_db
def test_matches_title_and_year_ignoring_case():
    alien = film("Alien", 1979)

    assert match("ALIEN", 1979) == alien


@pytest.mark.django_db
def test_matches_within_a_year_but_prefers_the_exact_year():
    near = film("Dune", 2022, vote_count=10_000)

    assert match("Dune", 2021) == near

    exact = film("Dune", 2021, vote_count=1)
    assert match("Dune", 2021) == exact


@pytest.mark.django_db
def test_does_not_match_a_same_titled_film_from_another_year():
    film("Solaris", 2002)

    assert match("Solaris", 1972) is None


@pytest.mark.django_db
def test_matches_original_titles():
    amelie = film("Amélie", 2001, original_title="Le Fabuleux Destin d'Amélie Poulain")

    assert match("Le Fabuleux Destin d'Amélie Poulain", 2001) == amelie


@pytest.mark.django_db
def test_prefers_the_most_voted_of_several_matches():
    film("Crash", 2004, vote_count=100)
    famous = film("Crash", 2004, vote_count=9_000)

    assert match("Crash", 2004) == famous
    assert match("Crash") == famous


@pytest.mark.django_db
def test_unknown_films_are_unmatched():
    assert match("Not A Film", 2000) is None
