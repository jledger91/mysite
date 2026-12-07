from __future__ import annotations

from dataclasses import dataclass, field

from django.contrib.auth.models import User
from django.db import transaction

from integrations.letterboxd.exports import LetterboxdRating
from integrations.letterboxd.matching import match_films
from reviews.models import Review


@dataclass
class ImportResult:
    imported: int = 0
    skipped: int = 0
    unmatched: list[dict] = field(default_factory=list)


@transaction.atomic
def import_ratings(user: User, ratings: list[LetterboxdRating]) -> ImportResult:
    """
    Saves each rating as a review without text. Films the user has already
    reviewed here are skipped, so an import never overwrites anything.
    """

    result = ImportResult()
    reviewed = set(Review.objects.filter(user=user).values_list("film_id", flat=True))
    reviews = []

    for rating, film in zip(ratings, match_films(ratings)):
        if film is None:
            result.unmatched.append({"name": rating.name, "year": rating.year})
        elif film.pk in reviewed:
            result.skipped += 1
        else:
            reviewed.add(film.pk)
            reviews.append(Review(user=user, film=film, rating=rating.rating))

    # bulk_create doesn't send post_save, so this doesn't queue a
    # recommendations refresh per review; the caller refreshes once.
    Review.objects.bulk_create(reviews)
    result.imported = len(reviews)
    return result
