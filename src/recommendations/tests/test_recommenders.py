import numpy as np
import pytest

from films.tests.factories import FilmFactory
from recommendations.engine import generate_recommendations
from recommendations.recommenders import Recommender
from recommendations.recommenders.base import rating_weight
from recommendations.recommenders.content import _mmr
from recommendations.tests.conftest import embed_all
from reviews.tests.factories import ReviewFactory
from users.models import WatchedFilm
from users.tests.factories import UserFactory


def recommended_ids(user):
    return [r.film_id for r in generate_recommendations(user)]


def ids(films):
    return {film.pk for film in films}


@pytest.mark.parametrize(
    "rating, weight", [(10, 1.0), (7, 0.4), (5, 0.0), (2, -0.6), (0, -1.0)]
)
def test_rating_weight_is_centred_on_five(rating, weight):
    assert rating_weight(rating) == pytest.approx(weight)


@pytest.mark.django_db
def test_recommends_films_like_the_ones_the_user_rated_highly(catalogue):
    user = UserFactory()
    ReviewFactory(user=user, film=catalogue["space"][0], rating=9)

    top_three = recommended_ids(user)[:3]

    assert set(top_three) == ids(catalogue["space"][1:])


@pytest.mark.django_db
def test_higher_ratings_pull_harder(catalogue):
    user = UserFactory()
    ReviewFactory(user=user, film=catalogue["space"][0], rating=10)
    ReviewFactory(user=user, film=catalogue["heist"][0], rating=6)

    top_three = recommended_ids(user)[:3]

    assert set(top_three) == ids(catalogue["space"][1:])


@pytest.mark.django_db
def test_low_ratings_push_away(catalogue):
    user = UserFactory()
    ReviewFactory(user=user, film=catalogue["space"][0], rating=8)
    ReviewFactory(user=user, film=catalogue["romance"][0], rating=1)

    recommended = recommended_ids(user)

    # Romance comes after the neutral heist films, despite romance and heist
    # being equally unrelated to space.
    last_heist = max(recommended.index(pk) for pk in ids(catalogue["heist"]))
    first_romance = min(recommended.index(pk) for pk in ids(catalogue["romance"][1:]))
    assert last_heist < first_romance


@pytest.mark.django_db
def test_reviewed_and_watched_films_are_not_recommended(catalogue):
    user = UserFactory()
    reviewed = catalogue["space"][0]
    watched = catalogue["space"][1]
    ReviewFactory(user=user, film=reviewed, rating=9)
    WatchedFilm.objects.create(user=user, film=watched)

    recommended = recommended_ids(user)

    assert reviewed.pk not in recommended
    assert watched.pk not in recommended


@pytest.mark.django_db
def test_reasons_name_the_rated_film_a_pick_resembles(catalogue):
    user = UserFactory()
    space, heist = catalogue["space"][0], catalogue["heist"][0]
    ReviewFactory(user=user, film=space, rating=9)
    ReviewFactory(user=user, film=heist, rating=8)

    for rec in generate_recommendations(user):
        if rec.film_id in ids(catalogue["space"]):
            assert rec.reason == f"Because you rated {space} 9/10"
        elif rec.film_id in ids(catalogue["heist"]):
            assert rec.reason == f"Because you rated {heist} 8/10"


@pytest.mark.django_db
def test_reasons_name_a_second_film_that_contributed_nearly_as_much(catalogue):
    user = UserFactory()
    loved, liked, barely = catalogue["space"][:3]
    ReviewFactory(user=user, film=loved, rating=10)
    ReviewFactory(user=user, film=liked, rating=8)
    # Weight 0.2, under half of loved's 1.0, so not named.
    ReviewFactory(user=user, film=barely, rating=6)

    rec = generate_recommendations(user)[0]

    assert rec.film_id == catalogue["space"][3].pk
    assert rec.reason == f"Because you rated {loved} 10/10 and {liked} 8/10"


@pytest.mark.django_db
def test_users_without_ratings_get_popular_films():
    user = UserFactory()
    obscure = FilmFactory(poster=None, vote_count=10, vote_average=9.9)
    good = FilmFactory(poster=None, vote_count=5000, vote_average=8.1)
    better = FilmFactory(poster=None, vote_count=20000, vote_average=8.7)
    embed_all()

    recs = generate_recommendations(user)

    assert [r.film_id for r in recs] == [better.pk, good.pk]
    assert {(r.strategy, r.reason) for r in recs} == {
        ("popular", "Popular with audiences")
    }
    assert obscure.pk not in recommended_ids(user)


@pytest.mark.django_db
def test_users_who_only_dislike_films_get_popular_films(catalogue):
    user = UserFactory()
    ReviewFactory(user=user, film=catalogue["space"][0], rating=2)
    popular = FilmFactory(poster=None, vote_count=5000, vote_average=8.0)

    recs = generate_recommendations(user)

    assert [(r.film_id, r.strategy) for r in recs] == [(popular.pk, "popular")]


@pytest.mark.django_db
def test_popular_films_fill_the_list_after_content_matches(catalogue):
    user = UserFactory()
    ReviewFactory(user=user, film=catalogue["space"][0], rating=9)
    # No synopsis, so never embedded: only the popular recommender finds it.
    popular = FilmFactory(poster=None, synopsis="", vote_count=5000, vote_average=8)

    recs = generate_recommendations(user)

    assert recs[-1].film_id == popular.pk
    assert recs[-1].strategy == "popular"
    assert {r.strategy for r in recs[:-1]} == {"content"}


def test_mmr_trades_relevance_for_variety():
    # Two near-duplicates and one different, slightly less relevant film.
    vectors = np.array([[1.0, 0.0], [0.999, 0.045], [0.0, 1.0]])
    relevance = np.array([1.0, 0.99, 0.9])

    assert _mmr(vectors, relevance, 2, lam=1.0) == [0, 1]
    assert _mmr(vectors, relevance, 2, lam=0.75) == [0, 2]


def test_recommenders_must_declare_a_strategy():
    with pytest.raises(TypeError, match="must set `strategy`"):

        class Nameless(Recommender):
            def recommend(self, taste, exclude_ids, limit):
                return []

    with pytest.raises(TypeError, match="must set `strategy`"):

        class Freeform(Recommender):
            strategy = "freeform"

            def recommend(self, taste, exclude_ids, limit):
                return []


@pytest.mark.django_db
def test_personal_recommenders_are_blended(catalogue):
    from films.models import Credit
    from people.tests.factories import PersonFactory

    user = UserFactory()
    liked = catalogue["space"][0]
    director = PersonFactory(name="Jo Director")
    Credit.objects.create(film=liked, person=director, role=Credit.Role.DIRECTOR)
    # Nothing like the liked film, but by the same director.
    by_director = catalogue["romance"][0]
    Credit.objects.create(film=by_director, person=director, role=Credit.Role.DIRECTOR)
    ReviewFactory(user=user, film=liked, rating=9)

    recs = {r.film_id: r for r in generate_recommendations(user)}

    assert recs[by_director.pk].strategy == "people"
    assert recs[by_director.pk].reason == "Directed by Jo Director"
    assert {recs[f.pk].strategy for f in catalogue["space"][1:]} == {"content"}
