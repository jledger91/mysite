import factory

from films.models import Credit
from films.tests.factories import FilmFactory
from people.models import Person


class PersonFactory(factory.django.DjangoModelFactory):
    """A Person factory."""

    class Meta:
        model = Person

    name = factory.Faker("name")


class CreditFactory(factory.django.DjangoModelFactory):
    """A Credit factory."""

    class Meta:
        model = Credit

    film = factory.SubFactory(FilmFactory, poster_url=None)
    person = factory.SubFactory(PersonFactory)
    role = Credit.Role.ACTOR
