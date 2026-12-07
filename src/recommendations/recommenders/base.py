from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar, Sequence, TypeVar

from django.contrib.auth.models import User

from recommendations.models import Recommendation
from reviews.models import Review

# Ratings are out of 10. 5 is neutral: further from it counts for more.
MAX_RATING = 10
NEUTRAL_RATING = 5

# A second film or person is named in a recommendation's reason when they
# explain at least this share as much of the pick as the first.
SECOND_REASON_SHARE = 0.5

T = TypeVar("T")


def rating_weight(rating: int) -> float:
    """
    How strongly a rating pulls towards (+) or pushes away from (-) a film:
    10 is +1, 7 is +0.4, 5 is 0 and 2 is -0.6.
    """

    return (rating - NEUTRAL_RATING) / (MAX_RATING - NEUTRAL_RATING)


def top_reasons(ranked: Sequence[tuple[float, T]]) -> list[T]:
    """
    From (contribution, item) pairs sorted best first, the items to name in
    a reason: the first, and the second if it explains at least
    `SECOND_REASON_SHARE` as much.
    """

    named = [ranked[0][1]]
    if (
        len(ranked) > 1
        and ranked[1][0] > 0
        and ranked[1][0] >= SECOND_REASON_SHARE * ranked[0][0]
    ):
        named.append(ranked[1][1])
    return named


@dataclass(frozen=True)
class UserTaste:
    """
    What the recommenders know about a user, read once per refresh: their
    ratings, how strongly each pulls (see `rating_weight`), and every film
    they've rated or watched.
    """

    user: User
    ratings: dict[int, int]
    weights: dict[int, float]
    seen_ids: frozenset[int]

    @classmethod
    def for_user(cls, user: User) -> UserTaste:
        ratings = dict(
            Review.objects.filter(user=user).values_list("film_id", "rating")
        )
        watched = user.watched_films.values_list("film_id", flat=True)
        return cls(
            user=user,
            ratings=ratings,
            weights={f: rating_weight(r) for f, r in ratings.items()},
            seen_ids=frozenset(ratings) | frozenset(watched),
        )


@dataclass(frozen=True)
class Candidate:
    """A film a recommender proposes, with its score and a reason to show."""

    film_id: int
    score: float
    reason: str = ""


class Recommender(ABC):
    """
    A way of finding films a user might like. Subclasses set `strategy`,
    which is stored on every Recommendation they produce, and implement
    `recommend`. Add a member to `Recommendation.Strategy` for each new one.

    Picks from every recommender that isn't a `fallback` are blended by rank
    (see `recommendations.engine`), each counting by its `weight`. Fallbacks
    only fill what's left of the list.
    """

    strategy: ClassVar[Recommendation.Strategy]
    weight: ClassVar[float] = 1.0
    fallback: ClassVar[bool] = False

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if not isinstance(getattr(cls, "strategy", None), Recommendation.Strategy):
            raise TypeError(
                f"{cls.__name__} must set `strategy` to a Recommendation.Strategy."
            )

    @abstractmethod
    def recommend(
        self, taste: UserTaste, exclude_ids: set[int], limit: int
    ) -> list[Candidate]:
        """
        Returns up to `limit` candidates for the user, best first. Films in
        `exclude_ids` (ones the user has seen, and for fallbacks ones already
        picked) must not be returned. Return none when there's nothing to go
        on.
        """
