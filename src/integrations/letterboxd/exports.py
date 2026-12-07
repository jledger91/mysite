"""
Reads ratings from a Letterboxd data export (Settings → Data → Export your
data): either the whole zip, or the `ratings.csv` inside it, whose columns
are `Date, Name, Year, Letterboxd URI, Rating`.
"""

from __future__ import annotations

import csv
import io
import posixpath
import zipfile
from typing import IO

from pydantic import BaseModel, ValidationError, field_validator

RATINGS_FILE = "ratings.csv"
REQUIRED_COLUMNS = {"Name", "Year", "Rating"}
# A full export zip is typically a few MB.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
# Even prolific users' ratings.csv is well under 1 MB; this guards against
# zip bombs.
MAX_RATINGS_FILE_BYTES = 20 * 1024 * 1024

# Letterboxd rates out of 5 stars in half-star steps; reviews here are out of
# 10, so a rating is the number of stars times two.
LETTERBOXD_MAX_STARS = 5
STARS_TO_RATING = 2


class InvalidExport(ValueError):
    """The file isn't a Letterboxd export or ratings.csv we can read."""


class LetterboxdRating(BaseModel):
    name: str
    year: int | None = None
    stars: float

    @field_validator("year", mode="before")
    @classmethod
    def blank_year_is_none(cls, value):
        return None if value in ("", None) else value

    @field_validator("stars")
    @classmethod
    def half_star_steps(cls, value: float) -> float:
        if not 0 < value <= LETTERBOXD_MAX_STARS or (value * 2) % 1:
            raise ValueError(
                f"must be 0.5 to {LETTERBOXD_MAX_STARS} stars in half-star steps"
            )
        return value

    @property
    def rating(self) -> int:
        """The rating out of 10."""

        return round(self.stars * STARS_TO_RATING)


def read_upload(file) -> list[LetterboxdRating]:
    """
    Reads ratings from an uploaded export zip or ratings.csv, rejecting
    files that are too large or have no ratings.
    """

    if file.size > MAX_UPLOAD_BYTES:
        raise InvalidExport("The file is too large.")

    ratings = read_ratings(file)
    if not ratings:
        raise InvalidExport("The file has no ratings.")
    return ratings


def read_ratings(file: IO[bytes]) -> list[LetterboxdRating]:
    """Parses a Letterboxd export zip or ratings.csv into ratings."""

    data = file.read()
    if zipfile.is_zipfile(io.BytesIO(data)):
        data = _ratings_csv_from_zip(data)

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidExport("Upload a Letterboxd export zip or its ratings.csv.")

    reader = csv.DictReader(io.StringIO(text))
    missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
    if missing:
        raise InvalidExport(
            f"This isn't a Letterboxd ratings.csv: it has no "
            f"{', '.join(sorted(missing))} column."
        )

    ratings = []
    # Line 1 is the header.
    for line, row in enumerate(reader, start=2):
        if not (row.get("Rating") or "").strip():
            continue
        try:
            ratings.append(
                LetterboxdRating(
                    name=row["Name"], year=row["Year"], stars=row["Rating"]
                )
            )
        except ValidationError as e:
            error = e.errors()[0]
            raise InvalidExport(
                f"Line {line}: {error['loc'][0]} {error['msg'].lower()}."
            )

    return ratings


def _ratings_csv_from_zip(data: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        # The export keeps ratings.csv at the top level; deleted/ and
        # likes/ hold other files of the same name.
        members = [
            info
            for info in archive.infolist()
            if posixpath.basename(info.filename) == RATINGS_FILE
        ]
        if not members:
            raise InvalidExport(f"This zip has no {RATINGS_FILE}.")

        member = min(members, key=lambda info: info.filename.count("/"))
        if member.file_size > MAX_RATINGS_FILE_BYTES:
            raise InvalidExport(f"{RATINGS_FILE} is too large.")

        return archive.read(member)
