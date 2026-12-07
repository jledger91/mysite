from __future__ import annotations

from django.contrib.auth.models import User

from films.models import Film
from recommendations.models import Recommendation
from recommendations.recommenders.base import MAX_RATING, Candidate, Recommender

# Only suggest films enough people have rated.
MIN_VOTES = 1000


class PopularRecommender(Recommender):
    """For users with no ratings to go on: well-rated, widely seen films."""

    strategy = Recommendation.Strategy.POPULAR
    fallback = True

    def recommend(
        self, user: User, exclude_ids: set[int], limit: int
    ) -> list[Candidate]:
        films = (
            Film.objects.exclude(pk__in=exclude_ids)
            .filter(vote_count__gte=MIN_VOTES, vote_average__isnull=False)
            .order_by("-vote_average", "-vote_count", "pk")
            .values_list("pk", "vote_average")[:limit]
        )
        return [
            Candidate(
                film_id=pk,
                score=vote_average / MAX_RATING,
                reason="Popular with audiences",
            )
            for pk, vote_average in films
        ]
