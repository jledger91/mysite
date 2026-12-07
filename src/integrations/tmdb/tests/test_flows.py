import datetime
from unittest import mock

import pytest
from requests import HTTPError

from films.models import Film
from integrations.tmdb import flows
from integrations.tmdb.filters import DiscoverFilters

PAGE_SIZE = 20


def _film(tmdb_id, release_date, country="GB", title=None):
    return {
        "id": tmdb_id,
        "title": title or f"Film {tmdb_id}",
        "original_title": title or f"Film {tmdb_id}",
        "original_language": "en",
        "release_date": release_date.isoformat(),
        "poster_path": None,
        "overview": "",
        "popularity": 1.0,
        "vote_average": 5.0,
        "origin_country": [country],
        "runtime": 90,
        "adult": False,
    }


class FakeTmdbApiClient:
    """An in-memory stand-in for TMDB's discover, changes and detail endpoints."""

    films: list[dict] = []
    changed_ids: list[int] = []
    changes_windows: list[tuple[datetime.date, datetime.date]] = []

    def discover_page(self, params, page=1):
        gte = datetime.date.fromisoformat(params["primary_release_date.gte"])
        lte = datetime.date.fromisoformat(params["primary_release_date.lte"])
        matches = [
            f
            for f in self.films
            if params["with_origin_country"] in f["origin_country"]
            and gte <= datetime.date.fromisoformat(f["release_date"]) <= lte
        ]
        total_pages = -(-len(matches) // PAGE_SIZE)
        return {
            "page": page,
            "total_results": len(matches),
            "total_pages": total_pages,
            "results": matches[(page - 1) * PAGE_SIZE : page * PAGE_SIZE],
        }

    def get_changes(self, start_date, end_date):
        self.changes_windows.append((start_date, end_date))
        yield from self.changed_ids

    def get_film_detail(self, tmdb_id):
        for film in self.films:
            if film["id"] == tmdb_id:
                return film
        raise HTTPError(response=mock.Mock(status_code=404))


@pytest.fixture
def tmdb():
    FakeTmdbApiClient.films = []
    FakeTmdbApiClient.changed_ids = []
    FakeTmdbApiClient.changes_windows = []
    with mock.patch.object(flows, "TmdbApiClient", FakeTmdbApiClient):
        yield FakeTmdbApiClient


def test_plan_partitions_by_country_and_decade():
    partitions = flows._plan_partitions(
        DiscoverFilters(countries=["GB", "FR"], year_from=2000, year_to=2024)
    )

    assert partitions == [
        flows.Partition("GB", 2000, 2009),
        flows.Partition("GB", 2010, 2019),
        flows.Partition("GB", 2020, 2024),
        flows.Partition("FR", 2000, 2009),
        flows.Partition("FR", 2010, 2019),
        flows.Partition("FR", 2020, 2024),
    ]


@pytest.mark.django_db(transaction=True)
def test_discover_films_syncs_only_matching_films(tmdb):
    tmdb.films = [
        *(
            _film(i, datetime.date(2020, 1, 1) + datetime.timedelta(days=i))
            for i in range(45)
        ),
        _film(1000, datetime.date(2020, 6, 1), country="FR"),
        _film(1001, datetime.date(1999, 6, 1)),
    ]

    total = flows.discover_films(countries=["GB"], year_from=2020, year_to=2020)

    assert total == 45
    assert Film.objects.count() == 45
    assert not Film.objects.filter(tmdb_id__in=[1000, 1001]).exists()


@pytest.mark.django_db(transaction=True)
def test_discover_films_splits_ranges_over_the_result_cap(tmdb):
    tmdb.films = [
        _film(i, datetime.date(2020, 1, 1) + datetime.timedelta(days=i * 7))
        for i in range(50)
    ]

    with mock.patch.object(flows, "MAX_RESULTS", 10):
        total = flows.discover_films(countries=["GB"], year_from=2020, year_to=2020)

    assert total == 50
    assert Film.objects.count() == 50


@pytest.mark.django_db(transaction=True)
def test_discover_films_updates_existing_films(tmdb):
    tmdb.films = [_film(1, datetime.date(2020, 1, 1), title="Old title")]
    flows.discover_films(countries=["GB"], year_from=2020, year_to=2020)

    tmdb.films = [_film(1, datetime.date(2020, 1, 1), title="New title")]
    flows.discover_films(countries=["GB"], year_from=2020, year_to=2020)

    assert list(Film.objects.values_list("tmdb_id", "title")) == [(1, "New title")]


@pytest.mark.django_db(transaction=True)
def test_sync_changes_upserts_details(tmdb):
    tmdb.films = [
        _film(1, datetime.date(2020, 1, 1)),
        _film(2, datetime.date(2021, 1, 1)),
    ]
    tmdb.changed_ids = [1, 2, 404]

    total = flows.sync_changes(
        start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 5)
    )

    assert total == 2
    assert Film.objects.get(tmdb_id=1).duration == datetime.timedelta(minutes=90)


@pytest.mark.django_db(transaction=True)
def test_sync_changes_resumes_from_prefect_run_history(tmdb):
    flows.sync_changes(
        start_date=datetime.date(2030, 1, 1), end_date=datetime.date(2030, 1, 10)
    )
    # A later backfill of an older window doesn't rewind the cursor.
    flows.sync_changes(
        start_date=datetime.date(2029, 6, 1), end_date=datetime.date(2029, 6, 2)
    )
    tmdb.changes_windows.clear()

    with mock.patch.object(flows, "_today", return_value=datetime.date(2030, 1, 12)):
        flows.sync_changes()

    assert tmdb.changes_windows == [
        (datetime.date(2030, 1, 10), datetime.date(2030, 1, 12))
    ]


def test_sync_changes_windows_are_at_most_14_days(tmdb):
    flows.collect_changed_ids.fn(datetime.date(2026, 1, 1), datetime.date(2026, 1, 31))

    assert tmdb.changes_windows == [
        (datetime.date(2026, 1, 1), datetime.date(2026, 1, 14)),
        (datetime.date(2026, 1, 15), datetime.date(2026, 1, 28)),
        (datetime.date(2026, 1, 29), datetime.date(2026, 1, 31)),
    ]
