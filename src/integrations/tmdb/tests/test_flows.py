import datetime
import logging
from unittest import mock

import pytest
from requests import HTTPError

from films.models import Credit, Film, Genre
from integrations.tmdb.filters import DiscoverFilters
from integrations.tmdb.flows import backfill_details as details
from integrations.tmdb.flows import discover_films as discover
from integrations.tmdb.flows import sync_changes as changes
from integrations.tmdb.flows import tasks
from people.models import Person

pytestmark = pytest.mark.usefixtures("prefect_harness")

PAGE_SIZE = 20
GENRES = {28: "Action", 35: "Comedy", 878: "Science Fiction"}


def _film(tmdb_id, release_date, country="GB", title=None, genre_ids=(), credits=None):
    return {
        "id": tmdb_id,
        "title": title or f"Film {tmdb_id}",
        "original_title": title or f"Film {tmdb_id}",
        "original_language": "en",
        "release_date": release_date.isoformat(),
        "poster_path": None,
        "overview": "",
        "genre_ids": list(genre_ids),
        # Only detail responses carry credits; see get_film_detail.
        "_credits": credits or {"cast": [], "crew": []},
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
    genres: dict[int, str] = {}

    def get_genres(self):
        return [{"id": i, "name": name} for i, name in self.genres.items()]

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
                # Details give genre objects in place of `genre_ids`.
                detail = {
                    k: v for k, v in film.items() if k not in ("genre_ids", "_credits")
                }
                detail["credits"] = film["_credits"]
                detail["genres"] = [
                    {"id": i, "name": GENRES.get(i, f"Genre {i}")}
                    for i in film["genre_ids"]
                ]
                return detail
        raise HTTPError(response=mock.Mock(status_code=404))


@pytest.fixture
def tmdb():
    FakeTmdbApiClient.films = []
    FakeTmdbApiClient.changed_ids = []
    FakeTmdbApiClient.changes_windows = []
    FakeTmdbApiClient.genres = dict(GENRES)
    with mock.patch.object(tasks, "TmdbApiClient", FakeTmdbApiClient):
        yield FakeTmdbApiClient


@pytest.mark.django_db(transaction=True)
class TestDiscoverFilms:
    """The `discover_films` flow."""

    def test_syncs_only_matching_films(self, tmdb):
        tmdb.films = [
            *(
                _film(i, datetime.date(2020, 1, 1) + datetime.timedelta(days=i))
                for i in range(45)
            ),
            _film(1000, datetime.date(2020, 6, 1), country="FR"),
            _film(1001, datetime.date(1999, 6, 1)),
        ]

        total = discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)

        assert total == 45
        assert Film.objects.count() == 45
        assert not Film.objects.filter(tmdb_id__in=[1000, 1001]).exists()

    def test_splits_ranges_over_the_result_cap(self, tmdb):
        tmdb.films = [
            _film(i, datetime.date(2020, 1, 1) + datetime.timedelta(days=i * 7))
            for i in range(50)
        ]

        with mock.patch.object(discover, "MAX_RESULTS", 10):
            total = discover.discover_films(
                countries=["GB"], year_from=2020, year_to=2020
            )

        assert total == 50
        assert Film.objects.count() == 50

    def test_splits_pages_across_tasks(self, tmdb):
        tmdb.films = [
            _film(i, datetime.date(2020, 1, 1) + datetime.timedelta(days=i))
            for i in range(PAGE_SIZE * 5 + 3)
        ]

        with mock.patch.object(discover, "PAGES_PER_TASK", 2):
            total = discover.discover_films(
                countries=["GB"], year_from=2020, year_to=2020
            )

        assert total == PAGE_SIZE * 5 + 3
        assert Film.objects.count() == PAGE_SIZE * 5 + 3

    def test_logs_the_films_synced(self, tmdb, caplog):
        tmdb.films = [
            _film(1, datetime.date(1995, 12, 15), title="Heat"),
            _film(2, datetime.date(1995, 9, 22), title="Se7en"),
        ]

        with caplog.at_level(logging.INFO, logger="prefect.task_runs"):
            discover.discover_films(countries=["GB"], year_from=1995, year_to=1995)

        assert "Synced 2 films:\nHeat (1995)\nSe7en (1995)" in caplog.text

    def test_updates_existing_films(self, tmdb):
        tmdb.films = [_film(1, datetime.date(2020, 1, 1), title="Old title")]
        discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)

        tmdb.films = [_film(1, datetime.date(2020, 1, 1), title="New title")]
        discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)

        assert list(Film.objects.values_list("tmdb_id", "title")) == [(1, "New title")]

    def test_syncs_genres(self, tmdb):
        tmdb.films = [
            _film(1, datetime.date(2020, 1, 1), genre_ids=[28, 878]),
            _film(2, datetime.date(2020, 1, 2), genre_ids=[35, 99999]),
        ]

        discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)

        assert Genre.objects.count() == 3
        assert _genres(1) == ["Action", "Science Fiction"]
        # Unknown to TMDB's genre list, so skipped.
        assert _genres(2) == ["Comedy"]

    def test_resyncing_a_film_replaces_its_genres(self, tmdb):
        tmdb.films = [_film(1, datetime.date(2020, 1, 1), genre_ids=[28, 878])]
        discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)

        tmdb.films = [_film(1, datetime.date(2020, 1, 1), genre_ids=[35])]
        discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)

        assert _genres(1) == ["Comedy"]

    def test_discover_leaves_credits_alone(self, tmdb):
        tmdb.films = [_film(1, datetime.date(2020, 1, 1), credits=ALIEN_CREDITS)]
        _sync_changed(tmdb, 1)

        discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)

        assert len(_credits(1)) == 4
        assert Film.objects.get(tmdb_id=1).details_synced_at is not None


def _genres(tmdb_id):
    return sorted(
        Film.objects.get(tmdb_id=tmdb_id).genres.values_list("name", flat=True)
    )


@pytest.mark.django_db(transaction=True)
class TestSyncChanges:
    """The `sync_changes` flow."""

    def test_syncs_genres_from_details(self, tmdb):
        tmdb.genres = {}
        tmdb.films = [_film(1, datetime.date(2020, 1, 1), genre_ids=[28, 12])]
        tmdb.changed_ids = [1]

        changes.sync_changes(
            start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 5)
        )

        # Detail responses name their genres, so they're created as needed.
        assert _genres(1) == ["Action", "Genre 12"]

    def test_syncs_credits(self, tmdb):
        tmdb.films = [_film(1, datetime.date(1979, 5, 25), credits=ALIEN_CREDITS)]

        _sync_changed(tmdb, 1)

        assert _credits(1) == [
            ("Sigourney Weaver", "actor", "Ripley"),
            ("Tom Skerritt", "actor", "Dallas"),
            ("Ridley Scott", "director", ""),
            ("Dan O'Bannon", "writer", ""),
        ]
        assert Film.objects.get(tmdb_id=1).details_synced_at is not None

    def test_resyncing_details_replaces_credits_and_updates_people(self, tmdb):
        tmdb.films = [_film(1, datetime.date(1979, 5, 25), credits=ALIEN_CREDITS)]
        _sync_changed(tmdb, 1)

        tmdb.films = [
            _film(
                1,
                datetime.date(1979, 5, 25),
                credits={
                    "cast": [],
                    "crew": [{"id": 20, "name": "Sir Ridley Scott", "job": "Director"}],
                },
            )
        ]
        _sync_changed(tmdb, 1)

        assert _credits(1) == [("Sir Ridley Scott", "director", "")]
        # People outlive a film's credits; they may be credited elsewhere.
        assert Person.objects.count() == 4

    def test_people_are_shared_across_films(self, tmdb):
        tmdb.films = [
            _film(1, datetime.date(1979, 5, 25), credits=ALIEN_CREDITS),
            _film(
                2,
                datetime.date(1982, 6, 25),
                credits={
                    "crew": [{"id": 20, "name": "Ridley Scott", "job": "Director"}]
                },
            ),
        ]

        _sync_changed(tmdb, 1, 2)

        ridley = Person.objects.get(tmdb_id=20)
        assert sorted(ridley.films.values_list("tmdb_id", flat=True)) == [1, 2]

    def test_upserts_details(self, tmdb):
        tmdb.films = [
            _film(1, datetime.date(2020, 1, 1)),
            _film(2, datetime.date(2021, 1, 1)),
        ]
        tmdb.changed_ids = [1, 2, 404]

        total = changes.sync_changes(
            start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 5)
        )

        assert total == 2
        assert Film.objects.get(tmdb_id=1).duration == datetime.timedelta(minutes=90)

    def test_resumes_from_prefect_run_history(self, tmdb):
        changes.sync_changes(
            start_date=datetime.date(2030, 1, 1), end_date=datetime.date(2030, 1, 10)
        )
        # A later backfill of an older window doesn't rewind the cursor.
        changes.sync_changes(
            start_date=datetime.date(2029, 6, 1), end_date=datetime.date(2029, 6, 2)
        )
        tmdb.changes_windows.clear()

        with mock.patch.object(
            changes.timezone,
            "now",
            return_value=datetime.datetime(2030, 1, 12, tzinfo=datetime.UTC),
        ):
            changes.sync_changes()

        assert tmdb.changes_windows == [
            (datetime.date(2030, 1, 10), datetime.date(2030, 1, 12))
        ]


ALIEN_CREDITS = {
    "cast": [
        {"id": 10, "name": "Sigourney Weaver", "character": "Ripley", "order": 0},
        {"id": 11, "name": "Tom Skerritt", "character": "Dallas", "order": 1},
    ],
    "crew": [
        {"id": 20, "name": "Ridley Scott", "job": "Director"},
        {"id": 21, "name": "Dan O'Bannon", "job": "Screenplay"},
        {"id": 21, "name": "Dan O'Bannon", "job": "Story"},
        {"id": 22, "name": "Someone", "job": "Gaffer"},
    ],
}


def _credits(tmdb_id):
    return list(
        Credit.objects.filter(film__tmdb_id=tmdb_id)
        .order_by("role", "billing_order", "person__name")
        .values_list("person__name", "role", "character")
    )


def _sync_changed(tmdb, *ids):
    tmdb.changed_ids = list(ids)
    changes.sync_changes(
        start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 5)
    )


@pytest.mark.django_db(transaction=True)
class TestBackfillDetails:
    """The `backfill_details` flow."""

    def test_fetches_missing_details_most_voted_first(self, tmdb):
        tmdb.films = [
            {**_film(i, datetime.date(2020, 1, 1)), "vote_count": votes}
            for i, votes in ((1, 5), (2, 500), (3, 50), (4, None))
        ]
        discover.discover_films(countries=["GB"], year_from=2020, year_to=2020)
        tmdb.films[0]["_credits"] = ALIEN_CREDITS
        fetched = []
        original = tmdb.get_film_detail

        def recording_detail(self, tmdb_id):
            fetched.append(tmdb_id)
            return original(self, tmdb_id)

        with mock.patch.object(tmdb, "get_film_detail", recording_detail):
            assert details.backfill_details(limit=2) == 2
            assert fetched == [2, 3]

            assert details.backfill_details(min_votes=1) == 1
            assert fetched == [2, 3, 1]

            assert details.backfill_details() == 1
            assert fetched == [2, 3, 1, 4]

            assert details.backfill_details() == 0

        assert len(_credits(1)) == 4
        assert not Film.objects.filter(details_synced_at__isnull=True).exists()


def test_sync_changes_windows_are_at_most_14_days(tmdb):
    tasks.collect_changed_ids.fn(datetime.date(2026, 1, 1), datetime.date(2026, 1, 31))

    assert tmdb.changes_windows == [
        (datetime.date(2026, 1, 1), datetime.date(2026, 1, 14)),
        (datetime.date(2026, 1, 15), datetime.date(2026, 1, 28)),
        (datetime.date(2026, 1, 29), datetime.date(2026, 1, 31)),
    ]
