"""
Recommenders: each finds films for a user in its own way.

Picks from the personal recommenders in `RECOMMENDERS` are blended by rank
(see `recommendations.engine`), each counting by its `weight`; `fallback`
recommenders, last, only fill what's left. To add one (e.g. collaborative
filtering over other users' reviews), subclass `Recommender` in a new module
here and add it to the list.
"""

from recommendations.recommenders.base import Candidate, Recommender, UserTaste
from recommendations.recommenders.content import ContentRecommender
from recommendations.recommenders.genre import GenreRecommender
from recommendations.recommenders.people import PeopleRecommender
from recommendations.recommenders.popular import PopularRecommender

RECOMMENDERS: list[Recommender] = [
    ContentRecommender(),
    PeopleRecommender(),
    GenreRecommender(),
    PopularRecommender(),
]

__all__ = [
    "RECOMMENDERS",
    "Candidate",
    "ContentRecommender",
    "GenreRecommender",
    "PeopleRecommender",
    "PopularRecommender",
    "Recommender",
    "UserTaste",
]
