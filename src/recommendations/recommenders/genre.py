from __future__ import annotations

from collections import defaultdict

from django.contrib.auth.models import User
from django.db.models import Avg

from films.models import Film, Genre
from recommendations.models import Recommendation
from recommendations.recommenders.base import (
    MAX_RATING,
    Candidate,
    Recommender,
    rating_weight,
)
from reviews.models import Review

# Neutral ratings added to each genre's tally, so a genre isn't your
# favourite on the strength of one film: one 10/10 horror gives horror an
# affinity of 0.25, four give 0.57.
AFFINITY_SHRINKAGE = 3
# Only suggest films enough people have rated. This is also the weight of
# the prior in each film's vote-weighted rating.
MIN_VOTES = 100


class GenreRecommender(Recommender):
    """
    Recommends well-rated films in the genres the user rates highly. Genres
    alone say little about a film, so this carries half the weight of the
    other personal recommenders.
    """

    strategy = Recommendation.Strategy.GENRE
    weight = 0.5

    def recommend(
        self, user: User, exclude_ids: set[int], limit: int
    ) -> list[Candidate]:
        affinity = self._genre_affinity(user)
        liked = {genre_id for genre_id, a in affinity.items() if a > 0}
        if not liked:
            return []

        films = self._candidate_films(liked, exclude_ids)
        if not films:
            return []

        # The catalogue's mean, not the candidates': they're all in genres
        # the user likes, so their mean would flatter thinly voted films.
        mean_rating = Film.objects.filter(vote_count__gte=MIN_VOTES).aggregate(
            mean=Avg("vote_average")
        )["mean"]
        scored = []
        for film_id, (genre_ids, rating, votes) in films.items():
            # Averaging over all the film's genres means an unloved one
            # counts against it.
            match = sum(affinity.get(g, 0.0) for g in genre_ids) / len(genre_ids)
            if match <= 0:
                continue
            quality = _weighted_rating(rating, votes, mean_rating) / MAX_RATING
            scored.append((match * quality, film_id, genre_ids))

        scored.sort(key=lambda s: (-s[0], s[1]))
        names = dict(Genre.objects.values_list("pk", "name"))
        return [
            Candidate(
                film_id=film_id,
                score=score,
                reason=_reason(genre_ids, affinity, names),
            )
            for score, film_id, genre_ids in scored[:limit]
        ]

    def _genre_affinity(self, user: User) -> dict[int, float]:
        """Each genre's rating weight, summed and shrunk towards neutral."""

        weights = {
            film_id: rating_weight(rating)
            for film_id, rating in Review.objects.filter(user=user).values_list(
                "film_id", "rating"
            )
        }
        totals: dict[int, float] = defaultdict(float)
        counts: dict[int, int] = defaultdict(int)
        for film_id, genre_id in Film.genres.through.objects.filter(
            film_id__in=weights
        ).values_list("film_id", "genre_id"):
            totals[genre_id] += weights[film_id]
            counts[genre_id] += 1

        return {g: totals[g] / (counts[g] + AFFINITY_SHRINKAGE) for g in totals}

    def _candidate_films(
        self, liked: set[int], exclude_ids: set[int]
    ) -> dict[int, tuple[list[int], float, int]]:
        """Well-voted films in a liked genre: their genres, rating and votes."""

        candidates = (
            Film.objects.filter(
                genres__in=liked,
                vote_count__gte=MIN_VOTES,
                vote_average__isnull=False,
            )
            .exclude(pk__in=exclude_ids)
            .values("pk")
        )
        films: dict[int, tuple[list[int], float, int]] = {}
        for film_id, genre_id, rating, votes in Film.genres.through.objects.filter(
            film_id__in=candidates
        ).values_list("film_id", "genre_id", "film__vote_average", "film__vote_count"):
            films.setdefault(film_id, ([], rating, votes))[0].append(genre_id)
        return films


def _weighted_rating(rating: float, votes: int, mean_rating: float) -> float:
    """
    A film's rating pulled towards the mean by `MIN_VOTES` phantom votes, so
    a 9.0 from 100 votes doesn't beat an 8.5 from 20,000.
    """

    return (votes * rating + MIN_VOTES * mean_rating) / (votes + MIN_VOTES)


def _reason(
    genre_ids: list[int], affinity: dict[int, float], names: dict[int, str]
) -> str:
    liked = sorted(
        (g for g in genre_ids if affinity.get(g, 0) > 0),
        key=lambda g: (-affinity[g], names[g]),
    )[:2]
    return f"Well rated in {' and '.join(names[g] for g in liked)}, " + (
        "a genre you rate highly" if len(liked) == 1 else "genres you rate highly"
    )
