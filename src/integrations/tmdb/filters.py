from __future__ import annotations

import datetime

import pycountry
from pydantic import BaseModel, Field, field_validator, model_validator

EARLIEST_YEAR = 1888


class DiscoverFilters(BaseModel):
    """User-supplied filters for TMDB's `/discover/movie` endpoint."""

    countries: list[str] | None = None
    year_from: int = EARLIEST_YEAR
    year_to: int = Field(default_factory=lambda: datetime.date.today().year)
    original_language: str | None = None
    genres: list[int] | None = None

    @field_validator("countries", mode="before")
    @classmethod
    def validate_countries(cls, value):
        if not value:
            return None

        codes = []
        for code in value:
            if pycountry.countries.get(alpha_2=str(code).upper()) is None:
                raise ValueError(f"Unknown ISO 3166-1 alpha-2 country code: {code}")
            codes.append(str(code).upper())
        return codes

    @field_validator("original_language")
    @classmethod
    def validate_language(cls, value):
        if value is None:
            return None
        if pycountry.languages.get(alpha_2=value.lower()) is None:
            raise ValueError(f"Unknown ISO 639-1 language code: {value}")
        return value.lower()

    @model_validator(mode="after")
    def validate_years(self):
        if self.year_from > self.year_to:
            raise ValueError("year_from must be less than or equal to year_to")
        return self

    def resolved_countries(self) -> list[str]:
        return self.countries or sorted(c.alpha_2 for c in pycountry.countries)

    def to_params(
        self,
        *,
        country: str,
        date_gte: datetime.date,
        date_lte: datetime.date,
    ) -> dict[str, str | int | bool]:
        params: dict[str, str | int | bool] = {
            "with_origin_country": country,
            "primary_release_date.gte": date_gte.isoformat(),
            "primary_release_date.lte": date_lte.isoformat(),
            "include_adult": False,
            "include_video": False,
            "sort_by": "primary_release_date.asc",
        }

        if self.original_language:
            params["with_original_language"] = self.original_language

        if self.genres:
            # Comma means AND in TMDB's discover filters.
            params["with_genres"] = ",".join(str(g) for g in self.genres)

        return params
