import datetime
from unittest import mock

from integrations.tmdb.api_clients import MAX_PAGES, TmdbApiClient


def _response(payload):
    response = mock.Mock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def _paginated(total_pages, results_per_page=1):
    def request(method, url, params=None, **kwargs):
        page = params["page"]
        return _response(
            {
                "page": page,
                "total_pages": total_pages,
                "results": [
                    {"id": page * 100 + i, "adult": i == 0}
                    for i in range(results_per_page)
                ],
            }
        )

    return request


def test_pagination_stops_at_total_pages():
    client = TmdbApiClient()
    with mock.patch.object(
        client.session, "request", side_effect=_paginated(3)
    ) as request:
        pages = list(
            client.exhaust_paginated_endpoint("GET", "/discover/movie", params={})
        )

    assert len(pages) == 3
    assert [c.kwargs["params"]["page"] for c in request.call_args_list] == [1, 2, 3]


def test_pagination_with_no_results_requests_one_page():
    client = TmdbApiClient()
    with mock.patch.object(
        client.session, "request", side_effect=_paginated(0)
    ) as request:
        pages = list(
            client.exhaust_paginated_endpoint("GET", "/discover/movie", params={})
        )

    assert len(pages) == 1
    assert request.call_count == 1


def test_pagination_is_capped_at_tmdb_max_pages():
    client = TmdbApiClient()
    with (
        mock.patch.object(
            client.session, "request", side_effect=_paginated(MAX_PAGES + 50)
        ),
        mock.patch("integrations.tmdb.rate_limiter.rate_limited"),
    ):
        pages = list(
            client.exhaust_paginated_endpoint("GET", "/discover/movie", params={})
        )

    assert len(pages) == MAX_PAGES


def test_get_changes_skips_adult_films():
    client = TmdbApiClient()
    with mock.patch.object(
        client.session, "request", side_effect=_paginated(2, results_per_page=2)
    ):
        ids = list(
            client.get_changes(datetime.date(2026, 1, 1), datetime.date(2026, 1, 2))
        )

    assert ids == [101, 201]
