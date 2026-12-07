import datetime

import pytest
from pydantic import ValidationError

from integrations.tmdb.filters import DiscoverFilters


def test_to_params_includes_only_given_filters():
    filters = DiscoverFilters(countries=["gb"], year_from=2000, year_to=2001)

    params = filters.to_params(
        country="GB",
        date_gte=datetime.date(2000, 1, 1),
        date_lte=datetime.date(2001, 12, 31),
    )

    assert params == {
        "with_origin_country": "GB",
        "primary_release_date.gte": "2000-01-01",
        "primary_release_date.lte": "2001-12-31",
        "include_adult": False,
        "include_video": False,
        "sort_by": "primary_release_date.asc",
    }


def test_to_params_with_language_and_genres():
    filters = DiscoverFilters(original_language="KO", genres=[27, 53])

    params = filters.to_params(
        country="KR",
        date_gte=datetime.date(2020, 1, 1),
        date_lte=datetime.date(2020, 12, 31),
    )

    assert params["with_original_language"] == "ko"
    assert params["with_genres"] == "27,53"


def test_countries_are_normalised_and_default_to_all():
    assert DiscoverFilters(countries=["gb", "Fr"]).countries == ["GB", "FR"]

    all_countries = DiscoverFilters().resolved_countries()
    assert "US" in all_countries
    assert len(all_countries) > 200


@pytest.mark.parametrize(
    "kwargs",
    [
        {"countries": ["XX"]},
        {"original_language": "zz"},
        {"year_from": 2020, "year_to": 2019},
    ],
)
def test_invalid_filters_are_rejected(kwargs):
    with pytest.raises(ValidationError):
        DiscoverFilters(**kwargs)
