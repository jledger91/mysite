from __future__ import annotations

import datetime
import logging
from typing import TYPE_CHECKING, Any, Iterator
from urllib.parse import urlencode

import requests
from django.conf import settings

from integrations.tmdb.rate_limiter import tmdb_rate_limit

if TYPE_CHECKING:
    from requests import Response

logger = logging.getLogger(__name__)

# TMDB refuses any page above 500 on paginated endpoints, so at most
# 500 * 20 = 10,000 results can be read for a single query.
MAX_PAGES = 500
MAX_RESULTS = MAX_PAGES * 20

# /movie/changes accepts a window of at most 14 days.
MAX_CHANGES_WINDOW_DAYS = 14


class TmdbApiClient:
    base_url = "https://api.themoviedb.org/3"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {settings.TMDB_READ_ACCESS_TOKEN}",
                "Accept": "application/json",
            }
        )

    @tmdb_rate_limit
    def request(
        self,
        method: str | bytes,
        endpoint: str,
        return_json: bool = True,
        raise_status_exception: bool = True,
        **kwargs,
    ) -> dict | Response:
        logger.debug(f"{method} - {endpoint}?{urlencode(kwargs.get('params', {}))}")

        response = self.session.request(method, f"{self.base_url}{endpoint}", **kwargs)

        if raise_status_exception:
            response.raise_for_status()

        if return_json:
            return response.json()

        return response

    def exhaust_paginated_endpoint(
        self, method: str, endpoint: str, *, params: dict[str, Any]
    ) -> Iterator[list[dict[str, Any]]]:
        first = self.request(method, endpoint, params={**params, "page": 1})
        yield first["results"]

        total_pages = min(first.get("total_pages") or 1, MAX_PAGES)
        for page in range(2, total_pages + 1):
            response = self.request(method, endpoint, params={**params, "page": page})
            yield response["results"]

    def discover_page(self, params: dict[str, Any], page: int = 1) -> dict[str, Any]:
        return self.request("GET", "/discover/movie", params={**params, "page": page})

    def get_changes(
        self, start_date: datetime.date, end_date: datetime.date
    ) -> Iterator[int]:
        """Yields IDs of non-adult films changed within the (<= 14 day) window."""

        for page in self.exhaust_paginated_endpoint(
            "GET",
            "/movie/changes",
            params={
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
        ):
            for item in page:
                if not item.get("adult"):
                    yield item["id"]

    def get_genres(self) -> list[dict[str, Any]]:
        return self.request("GET", "/genre/movie/list")["genres"]

    def get_film_detail(self, tmdb_id: int) -> dict[str, Any]:
        return self.request(
            "GET", f"/movie/{tmdb_id}", params={"append_to_response": "credits"}
        )
