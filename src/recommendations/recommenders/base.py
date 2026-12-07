from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

from django.contrib.auth.models import User

from recommendations.models import Recommendation

# Ratings are out of 10. 5 is neutral: further from it counts for more.
MAX_RATING = 10
NEUTRAL_RATING = 5

# Same damping as film search: ~37k TMDB votes gives a 2x boost, none 1x.
POPULARITY_DAMPING = 10.0


def rating_weight(rating: int) -> float:
    """
    How strongly a rating pulls towards (+) or pushes away from (-) a film:
    10 is +1, 7 is +0.4, 5 is 0 and 2 is -0.6.
    """

    return (rating - NEUTRAL_RATING) / (MAX_RATING - NEUTRAL_RATING)


def popularity_boost(vote_count: int | None) -> float:
    """1 for unseen films, rising slowly with the log of TMDB's vote count."""

    return 1.0 + math.log1p(vote_count or 0) / POPULARITY_DAMPING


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
        self, user: User, exclude_ids: set[int], limit: int
    ) -> list[Candidate]:
        """
        Returns up to `limit` candidates for the user, best first. Films in
        `exclude_ids` (ones the user has seen, and for fallbacks ones already
        picked) must not be returned. Return none when there's nothing to go
        on.
        """
