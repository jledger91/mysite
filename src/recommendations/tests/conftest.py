import pytest

from films.tests.factories import FilmFactory
from recommendations.embeddings import (
    embed_films,
    films_needing_embeddings,
    get_embedder,
)

SPACE = "astronaut spaceship galaxy alien planet orbit starship"
ROMANCE = "wedding love romance kiss heartbreak engagement bride"
HEIST = "heist robbery vault thief crew safecracker getaway"


def make_film(theme: str, title: str, **kwargs):
    return FilmFactory(poster=None, title=title, synopsis=f"{theme} {title}", **kwargs)


def embed_all() -> int:
    embedder = get_embedder()
    return embed_films(films_needing_embeddings(embedder.name), embedder)


@pytest.fixture
def catalogue(db):
    """Four films each of three distinct themes, all embedded."""

    films = {
        theme: [make_film(words, f"{theme} {i}") for i in range(4)]
        for theme, words in (("space", SPACE), ("romance", ROMANCE), ("heist", HEIST))
    }
    embed_all()
    return films
