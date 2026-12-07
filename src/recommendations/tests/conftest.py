import pytest

from recommendations.tests.helpers import HEIST, ROMANCE, SPACE, embed_all, make_film


@pytest.fixture
def catalogue(db):
    """Four films each of three distinct themes, all embedded."""

    films = {
        theme: [make_film(words, f"{theme} {i}") for i in range(4)]
        for theme, words in (("space", SPACE), ("romance", ROMANCE), ("heist", HEIST))
    }
    embed_all()
    return films
