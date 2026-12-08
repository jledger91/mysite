import datetime
from unittest import mock

from integrations.tmdb.filters import DiscoverFilters
from integrations.tmdb.flows import discover_films as discover
from integrations.tmdb.flows.tasks import DateWindow


def test_plan_windows_by_country_and_decade():
    planned = discover.plan_windows(
        DiscoverFilters(countries=["GB", "FR"], year_from=2000, year_to=2024)
    )

    assert [(w.country, w.start.year, w.end.year) for w in planned] == [
        ("GB", 2000, 2009),
        ("GB", 2010, 2019),
        ("GB", 2020, 2024),
        ("FR", 2000, 2009),
        ("FR", 2010, 2019),
        ("FR", 2020, 2024),
    ]
    assert planned[0].start == datetime.date(2000, 1, 1)
    assert planned[0].end == datetime.date(2009, 12, 31)


def test_halve_covers_the_window_without_overlap():
    window = DateWindow("GB", datetime.date(2020, 1, 1), datetime.date(2020, 1, 4))

    assert discover.halve(window) == (
        DateWindow("GB", datetime.date(2020, 1, 1), datetime.date(2020, 1, 2)),
        DateWindow("GB", datetime.date(2020, 1, 3), datetime.date(2020, 1, 4)),
    )


def test_page_chunks():
    with mock.patch.object(discover, "PAGES_PER_TASK", 2):
        assert discover.page_chunks(5) == [(1, 2), (3, 4), (5, 5)]
