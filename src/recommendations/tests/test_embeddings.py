import pytest

from films.models import Genre
from films.tests.factories import FilmFactory
from recommendations.embeddings import film_document, films_needing_embeddings
from recommendations.models import FilmEmbedding
from recommendations.tests.conftest import embed_all
from recommendations.tests.fakes import BagOfWordsEmbedder

NAME = BagOfWordsEmbedder.name


@pytest.mark.django_db
def test_films_without_a_synopsis_are_not_embedded():
    FilmFactory(poster=None, synopsis="")
    FilmFactory(poster=None, synopsis=None)
    with_synopsis = FilmFactory(poster=None)

    assert embed_all() == 1
    assert list(FilmEmbedding.objects.values_list("film_id", flat=True)) == [
        with_synopsis.pk
    ]


@pytest.mark.django_db
def test_unchanged_films_are_not_re_embedded():
    FilmFactory(poster=None)

    assert embed_all() == 1
    assert embed_all() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change",
    [
        lambda film: setattr(film, "synopsis", "Something else entirely."),
        lambda film: setattr(film, "title", "A New Title"),
    ],
)
def test_changed_films_are_re_embedded(change):
    film = FilmFactory(poster=None)
    embed_all()

    change(film)
    film.save()

    assert list(films_needing_embeddings(NAME)) == [film]
    assert embed_all() == 1


@pytest.mark.django_db
def test_genre_changes_re_embed_the_film():
    film = FilmFactory(poster=None)
    embed_all()

    film.genres.add(Genre.objects.create(tmdb_id=27, name="Horror"))

    assert list(films_needing_embeddings(NAME)) == [film]


@pytest.mark.django_db
def test_changing_the_embedding_model_re_embeds_everything():
    FilmFactory(poster=None)
    embed_all()

    assert films_needing_embeddings("another-model").count() == 1


@pytest.mark.django_db
def test_film_document_includes_title_year_genres_and_synopsis():
    film = FilmFactory(
        poster=None,
        title="Alien",
        release_date="1979-05-25",
        synopsis="In space, no one can hear you scream.",
    )
    film.refresh_from_db()
    film.genres.add(
        Genre.objects.create(tmdb_id=878, name="Science Fiction"),
        Genre.objects.create(tmdb_id=27, name="Horror"),
    )

    assert film_document(film) == (
        "Alien (1979)\n"
        "Genres: Horror, Science Fiction.\n"
        "In space, no one can hear you scream."
    )
