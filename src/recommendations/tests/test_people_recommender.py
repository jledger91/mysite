import pytest

from films.models import Credit
from films.tests.factories import FilmFactory
from people.tests.factories import PersonFactory
from recommendations.recommenders import UserTaste
from recommendations.recommenders.people import PeopleRecommender, credit_weight
from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory

Role = Credit.Role


def film(*credits, votes=1000):
    """A film with (person, role) or (person, role, billing_order) credits."""

    film = FilmFactory(poster=None, vote_count=votes)
    for person, role, *order in credits:
        Credit.objects.create(
            film=film, person=person, role=role, billing_order=(order or [None])[0]
        )
    return film


def recommend(user, exclude_ids=(), limit=10):
    # As the engine does, leave out films the user has rated.
    taste = UserTaste.for_user(user)
    return PeopleRecommender().recommend(
        taste, taste.seen_ids | set(exclude_ids), limit
    )


@pytest.fixture
def ridley(db):
    return PersonFactory(name="Ridley Scott")


@pytest.fixture
def sigourney(db):
    return PersonFactory(name="Sigourney Weaver")


@pytest.mark.parametrize(
    "role, order, weight",
    [
        (Role.DIRECTOR, None, 1.0),
        (Role.ACTOR, 0, 1.0),
        (Role.ACTOR, 3, 0.5),
        (Role.ACTOR, 9, 0.25),
        (Role.WRITER, None, 0.8),
        (Role.PRODUCER, None, 0.3),
    ],
)
def test_credit_weights(role, order, weight):
    assert credit_weight(role, order) == pytest.approx(weight)


@pytest.mark.django_db
def test_recommends_other_films_by_people_the_user_likes(ridley):
    user = UserFactory()
    ReviewFactory(user=user, film=film((ridley, Role.DIRECTOR)), rating=9)
    blade_runner = film((ridley, Role.DIRECTOR))
    film((PersonFactory(), Role.DIRECTOR))

    (rec,) = recommend(user)

    assert rec.film_id == blade_runner.pk
    assert rec.reason == "Directed by Ridley Scott"


@pytest.mark.django_db
def test_reasons_name_a_close_second_person(ridley, sigourney):
    user = UserFactory()
    ReviewFactory(
        user=user,
        film=film((ridley, Role.DIRECTOR), (sigourney, Role.ACTOR, 0)),
        rating=10,
    )
    film((ridley, Role.DIRECTOR), (sigourney, Role.ACTOR, 1))

    (rec,) = recommend(user)

    assert rec.reason == "Directed by Ridley Scott, starring Sigourney Weaver"


@pytest.mark.django_db
def test_lead_roles_count_for_more_than_bit_parts(sigourney):
    user = UserFactory()
    ReviewFactory(user=user, film=film((sigourney, Role.ACTOR, 0)), rating=9)
    lead = film((sigourney, Role.ACTOR, 0))
    cameo = film((sigourney, Role.ACTOR, 15))

    assert [c.film_id for c in recommend(user)] == [lead.pk, cameo.pk]


@pytest.mark.django_db
def test_disliked_people_count_against_a_film(ridley, sigourney):
    user = UserFactory()
    ReviewFactory(user=user, film=film((ridley, Role.DIRECTOR)), rating=8)
    ReviewFactory(user=user, film=film((sigourney, Role.ACTOR, 0)), rating=0)
    without = film((ridley, Role.DIRECTOR))
    film((ridley, Role.DIRECTOR), (sigourney, Role.ACTOR, 0))

    assert [c.film_id for c in recommend(user)] == [without.pk]


@pytest.mark.django_db
def test_excluded_films_and_users_without_liked_people(ridley):
    user = UserFactory()
    assert recommend(user) == []

    ReviewFactory(user=user, film=film((ridley, Role.DIRECTOR)), rating=9)
    other = film((ridley, Role.DIRECTOR))

    assert recommend(user, exclude_ids=[other.pk]) == []
