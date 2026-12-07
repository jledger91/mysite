import pytest

from films.tests.factories import FilmFactory
from recommendations.engine import generate_recommendations
from recommendations.models import Recommendation
from recommendations.recommenders import Candidate, Recommender
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory


class Fixed(Recommender):
    """Proposes the given films, in order, ignoring `exclude_ids`."""

    strategy = Recommendation.Strategy.CONTENT

    def __init__(self, *film_ids):
        self.film_ids = film_ids

    def recommend(self, user, exclude_ids, limit):
        return [
            Candidate(film_id=pk, score=1.0, reason="Fixed") for pk in self.film_ids
        ]


class Other(Fixed):
    strategy = Recommendation.Strategy.POPULAR


@pytest.fixture
def films(db):
    return [FilmFactory(poster=None) for _ in range(5)]


@pytest.mark.django_db
def test_later_recommenders_fill_what_is_left_in_order(films):
    user = UserFactory()
    a, b, c, d, _ = (film.pk for film in films)

    recs = generate_recommendations(
        user, limit=4, recommenders=[Fixed(a, b), Other(c, d, films[4].pk)]
    )

    assert [(r.film_id, r.strategy, r.rank) for r in recs] == [
        (a, "content", 1),
        (b, "content", 2),
        (c, "popular", 3),
        (d, "popular", 4),
    ]


@pytest.mark.django_db
def test_seen_and_duplicate_films_are_dropped_even_if_proposed(films):
    user = UserFactory()
    reviewed, watched, a, b, _ = (film.pk for film in films)
    ReviewFactory(user=user, film=films[0], rating=8)
    user.watched_films.create(film=films[1])

    recs = generate_recommendations(
        user, recommenders=[Fixed(reviewed, a, a), Other(watched, a, b)]
    )

    assert [(r.film_id, r.strategy) for r in recs] == [(a, "content"), (b, "popular")]


@pytest.mark.django_db
def test_generating_replaces_previous_recommendations(films):
    user = UserFactory()
    generate_recommendations(user, recommenders=[Fixed(films[0].pk)])

    recs = generate_recommendations(user, recommenders=[Fixed(films[1].pk)])

    assert list(user.recommendations.all()) == recs
    assert [r.film_id for r in recs] == [films[1].pk]
