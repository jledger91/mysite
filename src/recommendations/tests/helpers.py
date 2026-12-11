"""Helpers for building embedded test catalogues."""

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
    return FilmFactory(
        poster_url=None, title=title, synopsis=f"{theme} {title}", **kwargs
    )


def embed_all() -> int:
    embedder = get_embedder()
    return embed_films(films_needing_embeddings(embedder.name), embedder)
