import pytest

from films.models import Genre
from films.tests.factories import FilmFactory
from recommendations.recommenders import UserTaste
from recommendations.recommenders.genre import GenreRecommender
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory


@pytest.fixture
def genres(db):
    return {
        name: Genre.objects.create(tmdb_id=i, name=name)
        for i, name in enumerate(["Horror", "Comedy", "Science Fiction"])
    }


def film(*genres, votes=1000, rating=7.0):
    film = FilmFactory(poster=None, vote_count=votes, vote_average=rating)
    film.genres.set(genres)
    return film


def recommend(user, limit=10):
    # As the engine does, leave out films the user has rated.
    taste = UserTaste.for_user(user)
    return GenreRecommender().recommend(taste, set(taste.seen_ids), limit)


@pytest.mark.django_db
def test_recommends_well_rated_films_in_liked_genres(genres):
    user = UserFactory()
    for _ in range(2):
        ReviewFactory(user=user, film=film(genres["Horror"]), rating=9)
        ReviewFactory(user=user, film=film(genres["Comedy"]), rating=2)
    great = film(genres["Horror"], rating=8.5)
    good = film(genres["Horror"], rating=6.5)
    film(genres["Comedy"], rating=9.0)

    recs = recommend(user)

    assert [c.film_id for c in recs] == [great.pk, good.pk]
    assert recs[0].reason == "Well rated in Horror, a genre you rate highly"


@pytest.mark.django_db
def test_disliked_genres_count_against_a_film(genres):
    user = UserFactory()
    ReviewFactory(user=user, film=film(genres["Horror"]), rating=10)
    ReviewFactory(user=user, film=film(genres["Comedy"]), rating=0)
    pure = film(genres["Horror"])
    film(genres["Horror"], genres["Comedy"])

    assert [c.film_id for c in recommend(user)] == [pure.pk]


@pytest.mark.django_db
def test_reasons_name_up_to_two_liked_genres(genres):
    user = UserFactory()
    ReviewFactory(user=user, film=film(genres["Horror"]), rating=10)
    ReviewFactory(user=user, film=film(genres["Science Fiction"]), rating=8)
    film(genres["Horror"], genres["Science Fiction"])

    (rec,) = recommend(user)

    assert rec.reason == (
        "Well rated in Horror and Science Fiction, genres you rate highly"
    )


@pytest.mark.django_db
def test_vote_counts_temper_ratings(genres):
    user = UserFactory()
    ReviewFactory(user=user, film=film(genres["Horror"]), rating=9)
    widely_seen = film(genres["Horror"], votes=20_000, rating=8.0)
    barely_seen = film(genres["Horror"], votes=100, rating=9.0)
    film(genres["Horror"], votes=99, rating=10.0)
    # Ordinary films, so the catalogue's mean rating is a realistic 6.5.
    for _ in range(3):
        film(genres["Comedy"], rating=5.0)

    assert [c.film_id for c in recommend(user)] == [widely_seen.pk, barely_seen.pk]


@pytest.mark.django_db
def test_nothing_without_a_liked_genre(genres):
    user = UserFactory()
    ReviewFactory(user=user, film=film(genres["Horror"]), rating=3)
    film(genres["Horror"])

    assert recommend(user) == []


@pytest.mark.django_db
def test_excluded_films_are_not_recommended(genres):
    user = UserFactory()
    ReviewFactory(user=user, film=film(genres["Horror"]), rating=9)
    excluded = film(genres["Horror"])

    taste = UserTaste.for_user(user)
    assert GenreRecommender().recommend(taste, taste.seen_ids | {excluded.pk}, 10) == []
