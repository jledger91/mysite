from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

from django.contrib.auth.models import User

from recommendations.models import Recommendation

# Ratings are out of 10.
MAX_RATING = 10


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
    """

    strategy: ClassVar[Recommendation.Strategy]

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
        `exclude_ids` (ones the user has seen, or that an earlier recommender
        already picked) must not be returned. Return none when there's
        nothing to go on, so the next recommender can fill the list.
        """
