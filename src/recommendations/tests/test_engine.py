import pytest

from films.tests.factories import FilmFactory
from recommendations.engine import generate_recommendations
from recommendations.models import Recommendation
from recommendations.recommenders import Candidate, Recommender
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory

Strategy = Recommendation.Strategy


class Fixed(Recommender):
    """Proposes the given films, in order, ignoring `exclude_ids`."""

    strategy = Strategy.CONTENT

    def __init__(self, *film_ids):
        self.film_ids = film_ids

    def recommend(self, taste, exclude_ids, limit):
        return [
            Candidate(film_id=pk, score=1.0, reason=self.strategy.label)
            for pk in self.film_ids
        ]


class Other(Fixed):
    strategy = Strategy.PEOPLE


class Heavy(Fixed):
    strategy = Strategy.GENRE
    weight = 2.0


class Fallback(Fixed):
    strategy = Strategy.POPULAR
    fallback = True


@pytest.fixture
def films(db):
    return [FilmFactory(poster=None).pk for _ in range(5)]


def blend(user, *recommenders, limit=20):
    return [
        (r.film_id, r.strategy, r.rank)
        for r in generate_recommendations(user, limit, list(recommenders))
    ]


@pytest.mark.django_db
def test_films_several_recommenders_agree_on_rank_first(films):
    a, b, c, *_ = films

    assert blend(UserFactory(), Fixed(a, b), Other(c, b)) == [
        (b, "content", 1),
        (a, "content", 2),
        (c, "people", 3),
    ]


@pytest.mark.django_db
def test_weights_shift_the_blend(films):
    a, b, *_ = films

    assert [pick[0] for pick in blend(UserFactory(), Fixed(a), Heavy(b))] == [b, a]


@pytest.mark.django_db
def test_picks_keep_the_reason_of_their_biggest_contributor(films):
    a, b, *_ = films

    recs = generate_recommendations(UserFactory(), recommenders=[Fixed(a, b), Other(b)])

    pick = next(r for r in recs if r.film_id == b)
    assert (pick.strategy, pick.reason) == ("people", Strategy.PEOPLE.label)


@pytest.mark.django_db
def test_fallbacks_only_fill_what_is_left(films):
    a, b, c, *_ = films

    assert blend(UserFactory(), Fallback(a, c), Fixed(a, b), limit=3) == [
        (a, "content", 1),
        (b, "content", 2),
        (c, "popular", 3),
    ]


@pytest.mark.django_db
def test_the_list_is_cut_to_the_limit(films):
    assert len(blend(UserFactory(), Fixed(*films), limit=3)) == 3


@pytest.mark.django_db
def test_seen_and_duplicate_films_are_dropped_even_if_proposed(films):
    user = UserFactory()
    reviewed, watched, a, b, _ = films
    ReviewFactory(user=user, film_id=reviewed, rating=8)
    user.watched_films.create(film_id=watched)

    assert blend(user, Fixed(reviewed, a, a), Fallback(watched, a, b)) == [
        (a, "content", 1),
        (b, "popular", 2),
    ]


@pytest.mark.django_db
def test_generating_replaces_previous_recommendations(films):
    user = UserFactory()
    generate_recommendations(user, recommenders=[Fixed(films[0])])

    recs = generate_recommendations(user, recommenders=[Fixed(films[1])])

    assert list(user.recommendations.all()) == recs
    assert [r.film_id for r in recs] == [films[1]]
