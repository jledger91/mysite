"""
Builds each user's list of recommendations from the recommenders in
`recommendations.recommenders.RECOMMENDERS`, asked in order.
"""

from __future__ import annotations

from django.contrib.auth.models import User
from django.db import transaction

from recommendations.models import Recommendation
from recommendations.recommenders import RECOMMENDERS, Candidate, Recommender
from reviews.models import Review

DEFAULT_LIMIT = 20


def _seen_film_ids(user: User) -> set[int]:
    return set(
        Review.objects.filter(user=user).values_list("film_id", flat=True)
    ) | set(user.watched_films.values_list("film_id", flat=True))


@transaction.atomic
def generate_recommendations(
    user: User,
    limit: int = DEFAULT_LIMIT,
    recommenders: list[Recommender] | None = None,
) -> list[Recommendation]:
    """
    Replaces the user's recommendations with a fresh list: each recommender
    fills what's left of it, and films the user has reviewed or watched are
    left out.
    """

    exclude_ids = _seen_film_ids(user)
    picks: list[tuple[Recommender, Candidate]] = []

    for recommender in RECOMMENDERS if recommenders is None else recommenders:
        needed = limit - len(picks)
        if needed <= 0:
            break
        for candidate in recommender.recommend(user, exclude_ids, needed)[:needed]:
            # Don't trust every recommender to honour `exclude_ids`.
            if candidate.film_id in exclude_ids:
                continue
            picks.append((recommender, candidate))
            exclude_ids.add(candidate.film_id)

    # Later recommenders only fill gaps, so rank is the order picks were
    # collected in, not their scores, which aren't comparable across
    # strategies.
    Recommendation.objects.filter(user=user).delete()
    return Recommendation.objects.bulk_create(
        [
            Recommendation(
                user=user,
                film_id=candidate.film_id,
                rank=rank,
                score=candidate.score,
                strategy=recommender.strategy,
                reason=candidate.reason,
            )
            for rank, (recommender, candidate) in enumerate(picks, start=1)
        ]
    )
