import io
import zipfile

HEADER = "Date,Name,Year,Letterboxd URI,Rating\n"


def ratings_csv(*rows: tuple[str, str, str]) -> bytes:
    """A ratings.csv with (name, year, stars) rows."""

    lines = [
        f'2024-01-0{i % 9 + 1},"{name}",{year},https://boxd.it/{i},{stars}\n'
        for i, (name, year, stars) in enumerate(rows)
    ]
    return (HEADER + "".join(lines)).encode()


def export_zip(ratings: bytes, *, likes_ratings: bytes | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("profile.csv", "Username\nsomeone\n")
        archive.writestr("ratings.csv", ratings)
        if likes_ratings is not None:
            archive.writestr("deleted/ratings.csv", likes_ratings)
    return buffer.getvalue()
