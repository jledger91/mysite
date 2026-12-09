import factory

from films.models import Film, Genre


class GenreFactory(factory.django.DjangoModelFactory):
    """A Genre factory."""

    class Meta:
        model = Genre
        django_get_or_create = ("name",)

    tmdb_id = factory.Sequence(lambda n: n + 1)
    name = factory.Sequence(lambda n: f"Genre {n}")


class FilmFactory(factory.django.DjangoModelFactory):
    """A Film factory."""

    class Meta:
        model = Film

    title = factory.Faker("sentence", nb_words=3)
    poster = factory.django.ImageField(
        color="black",
        height=755,
        width=510,
    )
    release_date = factory.Faker("date_object")
    duration = factory.Faker("time")
    synopsis = factory.Faker("paragraph", nb_sentences=10)
    rating = factory.Faker("random_element", elements=Film.Rating.values)

    @factory.post_generation
    def genres(self, create, extracted, **kwargs):
        """`FilmFactory(genres=[...])` sets the film's genres."""

        if create and extracted:
            self.genres.set(extracted)
