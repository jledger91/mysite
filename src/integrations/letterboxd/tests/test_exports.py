import io
import zipfile

import pytest

from integrations.letterboxd.exports import InvalidExport, read_ratings
from integrations.letterboxd.tests.conftest import export_zip, ratings_csv


def read(data: bytes):
    return read_ratings(io.BytesIO(data))


def test_reads_ratings_csv():
    ratings = read(ratings_csv(("Alien", "1979", "4.5"), ("Heat", "", "3")))

    assert [(r.name, r.year, r.stars) for r in ratings] == [
        ("Alien", 1979, 4.5),
        ("Heat", None, 3.0),
    ]


@pytest.mark.parametrize(
    "stars, rating", [("0.5", 1), ("2.5", 5), ("3", 6), ("4.5", 9), ("5", 10)]
)
def test_stars_out_of_five_are_doubled_to_a_rating_out_of_ten(stars, rating):
    (parsed,) = read(ratings_csv(("Alien", "1979", stars)))

    assert parsed.rating == rating


def test_reads_the_top_level_ratings_csv_from_an_export_zip():
    data = export_zip(
        ratings_csv(("Alien", "1979", "4")),
        likes_ratings=ratings_csv(("Deleted", "2000", "1")),
    )

    assert [r.name for r in read(data)] == ["Alien"]


def test_handles_a_byte_order_mark():
    (parsed,) = read(b"\xef\xbb\xbf" + ratings_csv(("Alien", "1979", "4")))

    assert parsed.name == "Alien"


def test_skips_rows_without_a_rating():
    assert [
        r.name for r in read(ratings_csv(("Alien", "1979", "4"), ("Heat", "1995", "")))
    ] == ["Alien"]


@pytest.mark.parametrize(
    "data, message",
    [
        (b"Title,Score\nAlien,4\n", "no Name, Rating, Year column"),
        (ratings_csv(("Alien", "1979", "4.2")), "Line 2: stars"),
        (ratings_csv(("Alien", "1979", "6")), "Line 2: stars"),
        (ratings_csv(("Alien", "nineteen", "4")), "Line 2: year"),
        (b"\xff\xfe\x00\x80", "Upload a Letterboxd export"),
    ],
)
def test_rejects_files_that_are_not_letterboxd_ratings(data, message):
    with pytest.raises(InvalidExport, match=message):
        read(data)


def test_rejects_a_zip_without_ratings():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("profile.csv", "Username\n")

    with pytest.raises(InvalidExport, match="no ratings.csv"):
        read(buffer.getvalue())
