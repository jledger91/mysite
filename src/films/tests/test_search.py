import pytest
from django.urls import reverse

from films.models import Film
from films.tests.factories import FilmFactory


def _film(title, votes=None, synopsis="", **kwargs):
    return FilmFactory(
        title=title,
        original_title=title,
        synopsis=synopsis,
        vote_count=votes,
        poster=None,
        **kwargs,
    )


def _search(query):
    return list(Film.objects.search(query).values_list("title", "vote_count"))


@pytest.mark.django_db
def test_popular_exact_title_ranks_first():
    _film("Alien", votes=3)
    _film("Aliens", votes=10_000)
    _film("Alien", votes=15_000)
    _film("Paddington", votes=5_000)

    results = _search("alien")

    assert results[0] == ("Alien", 15_000)
    assert ("Aliens", 10_000) in results
    assert ("Paddington", 5_000) not in results


@pytest.mark.django_db
def test_title_match_outranks_synopsis_match():
    _film("Jaws", votes=100)
    _film("Deep Blue Sea", votes=100, synopsis="Scientists try to outsmart jaws.")

    assert [title for title, _ in _search("jaws")] == ["Jaws", "Deep Blue Sea"]


@pytest.mark.django_db
def test_typos_match_titles():
    _film("The Godfather", votes=20_000)

    assert _search("godfathr") == [("The Godfather", 20_000)]


@pytest.mark.django_db
def test_stop_word_titles_match():
    _film("It", votes=1_000)
    _film("Us", votes=1_000)

    assert _search("it") == [("It", 1_000)]


@pytest.mark.django_db
def test_synopsis_is_stemmed():
    _film("Jaws", synopsis="A police chief hunts a great white shark.")

    assert _search("hunting sharks") == [("Jaws", None)]


@pytest.mark.django_db
def test_search_chains_with_other_filters():
    _film("Alien", votes=15_000, rating="15")
    _film("Alien", votes=3, rating="PG")

    assert list(
        Film.objects.filter(rating="PG")
        .search("alien")
        .values_list("vote_count", flat=True)
    ) == [3]


@pytest.mark.django_db
def test_search_endpoint_ranks_results(client):
    _film("Alien", votes=3)
    _film("Alien", votes=15_000)

    response = client.get(reverse("api:films:films-list"), {"search": "alien"})
    results = response.json()["results"]

    assert [f["voteCount"] for f in results] == [15_000, 3]
    assert results[0]["searchRank"] > results[1]["searchRank"]


@pytest.mark.django_db
def test_search_rank_is_omitted_when_not_searching(client):
    _film("Alien")

    response = client.get(reverse("api:films:films-list"))

    assert "searchRank" not in response.json()["results"][0]


@pytest.mark.django_db
def test_admin_search_is_ranked(admin_client):
    _film("Alien", votes=3)
    _film("Alien", votes=15_000)
    _film("Jaws", votes=10_000)

    response = admin_client.get(reverse("admin:films_film_changelist"), {"q": "alien"})

    films = list(response.context["cl"].result_list)
    assert [f.vote_count for f in films] == [15_000, 3]


@pytest.mark.django_db
def test_admin_column_ordering_overrides_rank(admin_client):
    _film("Alien", votes=3)
    _film("Alien", votes=15_000)

    url = reverse("admin:films_film_changelist")
    columns = admin_client.get(url).context["cl"].list_display
    vote_count_column = str(list(columns).index("vote_count"))

    response = admin_client.get(url, {"q": "alien", "o": vote_count_column})

    films = list(response.context["cl"].result_list)
    assert [f.vote_count for f in films] == [3, 15_000]


@pytest.mark.django_db
def test_blank_search_returns_everything(client):
    _film("Alien")
    _film("Jaws")

    response = client.get(reverse("api:films:films-list"), {"search": "  "})
    assert response.json()["count"] == 2
