"""
Recommenders: each finds films for a user in its own way.

`RECOMMENDERS` is the order they're asked in. Each fills what's left of the
user's list, so put the most personal first and fallbacks last. To add one
(e.g. collaborative filtering over other users' reviews), subclass
`Recommender` in a new module here and add it to the list.
"""

from recommendations.recommenders.base import Candidate, Recommender
from recommendations.recommenders.content import ContentRecommender
from recommendations.recommenders.popular import PopularRecommender

RECOMMENDERS: list[Recommender] = [ContentRecommender(), PopularRecommender()]

__all__ = [
    "RECOMMENDERS",
    "Candidate",
    "ContentRecommender",
    "PopularRecommender",
    "Recommender",
]
