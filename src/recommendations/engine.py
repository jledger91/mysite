"""
Builds each user's list of recommendations from the recommenders in
`recommendations.recommenders.RECOMMENDERS`.

Picks from the personal recommenders are blended by reciprocal rank fusion:
a film scores the sum, over recommenders that propose it, of
`weight / (RRF_K + rank)`. Ranks, not raw scores, are combined, because each
recommender scores on its own scale; films several recommenders agree on
rise to the top. Fallback recommenders then fill what's left of the list.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction

from recommendations.models import Recommendation
from recommendations.recommenders import RECOMMENDERS, Candidate, Recommender
from reviews.models import Review

DEFAULT_LIMIT = 20
# The usual RRF constant: it stops the top few ranks of any one recommender
# from dominating the blend.
RRF_K = 60
# Each personal recommender proposes this many times the list's length, so
# films ranked lower by one but backed by another can still make the cut.
POOL_FACTOR = 3


@dataclass
class Pick:
    recommender: Recommender
    candidate: Candidate
    score: float


def _seen_film_ids(user: User) -> set[int]:
    return set(
        Review.objects.filter(user=user).values_list("film_id", flat=True)
    ) | set(user.watched_films.values_list("film_id", flat=True))


def _blend(
    recommenders: list[Recommender], user: User, seen: set[int], limit: int
) -> list[Pick]:
    """
    The top `limit` films by rank fusion. Each keeps the reason and strategy
    of the recommender that contributed most to its score.
    """

    scores: dict[int, float] = defaultdict(float)
    best: dict[int, tuple[float, Recommender, Candidate]] = {}

    for recommender in recommenders:
        # Don't trust every recommender to honour `exclude_ids`, or to
        # propose each film once.
        candidates: dict[int, Candidate] = {}
        for candidate in recommender.recommend(user, seen, limit * POOL_FACTOR):
            if candidate.film_id not in seen:
                candidates.setdefault(candidate.film_id, candidate)

        for rank, candidate in enumerate(candidates.values(), start=1):
            contribution = recommender.weight / (RRF_K + rank)
            scores[candidate.film_id] += contribution
            if contribution > best.get(candidate.film_id, (0.0,))[0]:
                best[candidate.film_id] = (contribution, recommender, candidate)

    top = sorted(scores, key=lambda film_id: (-scores[film_id], film_id))[:limit]
    return [Pick(best[f][1], best[f][2], scores[f]) for f in top]


@transaction.atomic
def generate_recommendations(
    user: User,
    limit: int = DEFAULT_LIMIT,
    recommenders: list[Recommender] | None = None,
) -> list[Recommendation]:
    """
    Replaces the user's recommendations with a fresh list, leaving out films
    the user has reviewed or watched.
    """

    recommenders = RECOMMENDERS if recommenders is None else recommenders
    exclude_ids = _seen_film_ids(user)

    picks = _blend(
        [r for r in recommenders if not r.fallback], user, exclude_ids, limit
    )
    exclude_ids |= {pick.candidate.film_id for pick in picks}

    for fallback in (r for r in recommenders if r.fallback):
        if len(picks) >= limit:
            break
        for candidate in fallback.recommend(user, exclude_ids, limit - len(picks)):
            # Filter before counting: a fallback that ignores `exclude_ids`
            # mustn't use up the slots it was offered.
            if len(picks) >= limit:
                break
            if candidate.film_id in exclude_ids:
                continue
            picks.append(Pick(fallback, candidate, candidate.score))
            exclude_ids.add(candidate.film_id)

    Recommendation.objects.filter(user=user).delete()
    return Recommendation.objects.bulk_create(
        [
            Recommendation(
                user=user,
                film_id=pick.candidate.film_id,
                rank=rank,
                score=pick.score,
                strategy=pick.recommender.strategy,
                reason=pick.candidate.reason,
            )
            for rank, pick in enumerate(picks, start=1)
        ]
    )
