from __future__ import annotations

from collections import defaultdict

from django.contrib.auth.models import User

from films.models import Credit, Film
from people.models import Person
from recommendations.models import Recommendation
from recommendations.recommenders.base import (
    Candidate,
    Recommender,
    popularity_boost,
    rating_weight,
)
from reviews.models import Review

Role = Credit.Role

# How much a credit in each role says about a film.
ROLE_WEIGHTS = {
    Role.ACTOR: 1.0,
    Role.DIRECTOR: 1.0,
    Role.WRITER: 0.8,
    Role.COMPOSER: 0.4,
    Role.CINEMATOGRAPHER: 0.4,
    Role.EDITOR: 0.3,
    Role.PRODUCER: 0.3,
}
# Actors count less the lower they're billed: the lead in full, the 4th
# billed half, the 10th about a quarter.
BILLING_DECAY = 3
UNBILLED_ORDER = 20

# The people the user likes most whose other films are considered.
PEOPLE_POOL = 300
# A second person is named in a recommendation's reason when they explain at
# least this share as much of the pick as the first.
SECOND_REASON_SHARE = 0.5

ROLE_PHRASES = {
    Role.ACTOR: "starring",
    Role.DIRECTOR: "directed by",
    Role.WRITER: "written by",
    Role.PRODUCER: "produced by",
    Role.COMPOSER: "music by",
    Role.CINEMATOGRAPHER: "shot by",
    Role.EDITOR: "edited by",
}


def credit_weight(role: str, billing_order: int | None) -> float:
    weight = ROLE_WEIGHTS[role]
    if role == Role.ACTOR:
        order = UNBILLED_ORDER if billing_order is None else billing_order
        weight /= 1 + order / BILLING_DECAY
    return weight


class PeopleRecommender(Recommender):
    """
    Recommends films by the people (actors, directors, writers and so on)
    whose films the user rates highly. Each person's affinity is the sum of
    the user's rating weights for the films they're credited on, by how much
    their role counts; people in films the user disliked count against a
    film.
    """

    strategy = Recommendation.Strategy.PEOPLE

    def recommend(
        self, user: User, exclude_ids: set[int], limit: int
    ) -> list[Candidate]:
        affinity = self._person_affinity(user)
        liked = sorted(
            (p for p, a in affinity.items() if a > 0), key=lambda p: -affinity[p]
        )[:PEOPLE_POOL]
        if not liked:
            return []

        # Per film, each person's strongest contribution and its role.
        contributions: dict[int, dict[int, tuple[float, str]]] = defaultdict(dict)

        def add(film_id, person_id, role, billing_order):
            value = affinity[person_id] * credit_weight(role, billing_order)
            best = contributions[film_id].get(person_id)
            if best is None or abs(value) > abs(best[0]):
                contributions[film_id][person_id] = (value, role)

        credit_fields = ("film_id", "person_id", "role", "billing_order")
        for credit in (
            Credit.objects.filter(person_id__in=liked)
            .exclude(film_id__in=exclude_ids)
            .values_list(*credit_fields)
        ):
            add(*credit)

        disliked = [p for p, a in affinity.items() if a < 0]
        if disliked and contributions:
            for credit in Credit.objects.filter(
                film_id__in=list(contributions), person_id__in=disliked
            ).values_list(*credit_fields):
                add(*credit)

        votes = dict(
            Film.objects.filter(pk__in=list(contributions)).values_list(
                "pk", "vote_count"
            )
        )
        scored = []
        for film_id, people in contributions.items():
            score = sum(value for value, _ in people.values())
            if score > 0:
                scored.append((score * popularity_boost(votes[film_id]), film_id))
        scored.sort(key=lambda s: (-s[0], s[1]))
        top = scored[:limit]

        names = dict(
            Person.objects.filter(
                pk__in={p for _, f in top for p in contributions[f]}
            ).values_list("pk", "name")
        )
        return [
            Candidate(
                film_id=film_id,
                score=score,
                reason=_reason(contributions[film_id], names),
            )
            for score, film_id in top
        ]

    def _person_affinity(self, user: User) -> dict[int, float]:
        weights = {
            film_id: rating_weight(rating)
            for film_id, rating in Review.objects.filter(user=user).values_list(
                "film_id", "rating"
            )
        }
        affinity: dict[int, float] = defaultdict(float)
        for film_id, person_id, role, billing_order in Credit.objects.filter(
            film_id__in=weights
        ).values_list("film_id", "person_id", "role", "billing_order"):
            affinity[person_id] += weights[film_id] * credit_weight(role, billing_order)
        return affinity


def _reason(people: dict[int, tuple[float, str]], names: dict[int, str]) -> str:
    """Names the person who most explains a pick, and a close second."""

    ranked = sorted(
        ((value, person_id, role) for person_id, (value, role) in people.items()),
        key=lambda c: (-c[0], names[c[1]]),
    )
    named = ranked[:1] + [
        c
        for c in ranked[1:2]
        if c[0] > 0 and c[0] >= SECOND_REASON_SHARE * ranked[0][0]
    ]
    reason = ", ".join(f"{ROLE_PHRASES[role]} {names[p]}" for _, p, role in named)
    return reason[0].upper() + reason[1:]
