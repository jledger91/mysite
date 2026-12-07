from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.db.models import F
from pgvector.django import CosineDistance

from films.models import Film
from recommendations.models import FilmEmbedding, Recommendation
from recommendations.recommenders.base import MAX_RATING, Candidate, Recommender
from reviews.models import Review

# A rating of 5/10 is neutral. Further from 5 counts for more: 10 is +1,
# 7 is +0.4, 2 is -0.6.
NEUTRAL_RATING = 5

# How many nearest neighbours to fetch before reranking.
CANDIDATE_POOL = 200
# Same damping as film search: ~37k TMDB votes gives a 2x boost, none 1x.
POPULARITY_DAMPING = 10.0
# Maximal marginal relevance: 1.0 ranks purely by relevance; lower values
# trade relevance for variety, so one liked film doesn't fill the list with
# its sequels.
MMR_LAMBDA = 0.75
# A second rated film is named in a recommendation's reason when it explains
# at least this share as much of the pick as the first.
SECOND_REASON_SHARE = 0.5


def rating_weight(rating: int) -> float:
    """How strongly a rating pulls towards (+) or pushes away from (-) a film."""

    return (rating - NEUTRAL_RATING) / (MAX_RATING - NEUTRAL_RATING)


@dataclass(frozen=True)
class RatedFilm:
    film: Film
    rating: int
    weight: float
    embedding: np.ndarray


class ContentRecommender(Recommender):
    """
    Recommends films whose embeddings are close to the user's taste: the
    rating-weighted sum of the embeddings of every film they've rated, so
    loved films pull hardest and disliked ones push away.
    """

    strategy = Recommendation.Strategy.CONTENT

    def recommend(
        self, user: User, exclude_ids: set[int], limit: int
    ) -> list[Candidate]:
        rated = self._rated_films(user)
        liked = [r for r in rated if r.weight > 0]
        if not liked:
            # Without a positive signal the taste vector only says what to
            # avoid, and "opposite" isn't meaningful in embedding space.
            return []

        taste = sum(r.weight * r.embedding for r in rated)
        norm = np.linalg.norm(taste)
        if norm == 0:
            return []
        taste = taste / norm

        pool = self._nearest(taste, exclude_ids)
        if not pool:
            return []

        vectors = np.stack([np.asarray(e.embedding) for e in pool])
        relevance = (vectors @ taste) * np.array(
            [_popularity_boost(e.vote_count) for e in pool]
        )
        chosen = _mmr(vectors, relevance, limit, MMR_LAMBDA)

        liked_vectors = np.stack([r.embedding for r in liked])
        liked_weights = np.array([r.weight for r in liked])

        return [
            Candidate(
                film_id=pool[i].film_id,
                score=float(relevance[i]),
                # How much each liked film explains this pick.
                reason=_reason(liked, (liked_vectors @ vectors[i]) * liked_weights),
            )
            for i in chosen
        ]

    def _rated_films(self, user: User) -> list[RatedFilm]:
        reviews = (
            Review.objects.filter(user=user, film__embedding__isnull=False)
            .select_related("film", "film__embedding")
            .order_by("pk")
        )
        return [
            RatedFilm(
                film=review.film,
                rating=review.rating,
                weight=rating_weight(review.rating),
                embedding=np.asarray(review.film.embedding.embedding),
            )
            for review in reviews
        ]

    def _nearest(self, taste: np.ndarray, exclude_ids: set[int]) -> list:
        with transaction.atomic(), connection.cursor() as cursor:
            # HNSW returns at most `ef_search` rows (default 40), and fewer
            # when rows are filtered out after the scan. Widen the search and
            # let pgvector keep scanning until the filter is satisfied.
            cursor.execute(f"SET LOCAL hnsw.ef_search = {CANDIDATE_POOL}")
            cursor.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")

            return list(
                FilmEmbedding.objects.exclude(film_id__in=exclude_ids)
                .annotate(
                    distance=CosineDistance("embedding", taste),
                    vote_count=F("film__vote_count"),
                )
                .order_by("distance")[:CANDIDATE_POOL]
            )


def _reason(liked: list[RatedFilm], contributions: np.ndarray) -> str:
    """Names the liked film that most explains a pick, and a close second."""

    order = np.argsort(contributions)[::-1]
    named = [liked[order[0]]]
    if (
        len(order) > 1
        and contributions[order[1]] > 0
        and contributions[order[1]] >= SECOND_REASON_SHARE * contributions[order[0]]
    ):
        named.append(liked[order[1]])

    return "Because you rated " + " and ".join(
        f"{r.film} {r.rating}/{MAX_RATING}" for r in named
    )


def _popularity_boost(vote_count: int | None) -> float:
    return 1.0 + math.log1p(vote_count or 0) / POPULARITY_DAMPING


def _mmr(vectors: np.ndarray, relevance: np.ndarray, k: int, lam: float) -> list[int]:
    """
    Picks k rows by maximal marginal relevance: each pick maximises
    lam * relevance - (1 - lam) * (similarity to the closest film already
    picked).
    """

    k = min(k, len(vectors))
    similarity = vectors @ vectors.T
    chosen: list[int] = []
    remaining = list(range(len(vectors)))

    while len(chosen) < k:
        if chosen:
            redundancy = similarity[np.ix_(remaining, chosen)].max(axis=1)
        else:
            redundancy = np.zeros(len(remaining))
        scores = lam * relevance[remaining] - (1 - lam) * redundancy
        best = remaining[int(np.argmax(scores))]
        chosen.append(best)
        remaining.remove(best)

    return chosen
