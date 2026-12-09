from __future__ import annotations

import math

from django.contrib.postgres.search import (
    SearchQuery,
    SearchRank,
    TrigramWordSimilarity,
)
from django.db import models
from django.db.models import (
    Avg,
    Case,
    F,
    FloatField,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce, Ln

SEARCH_EXACT_TITLE_BONUS = 1.0
# Divisor for ln(1 + votes): ~37k votes (the most-voted films) gives a ~2x
# boost, 100 votes ~1.5x, none 1x. Shared by search and the recommenders.
POPULARITY_DAMPING = 10.0


def popularity_boost(vote_count: int | None) -> float:
    """1 for unseen films, rising slowly with the log of TMDB's vote count."""

    return 1.0 + math.log1p(vote_count or 0) / POPULARITY_DAMPING


def popularity_boost_expression():
    """`popularity_boost`, as a database expression over `vote_count`."""

    return Value(1.0) + Ln(
        Value(1.0) + Coalesce(F("vote_count"), Value(0), output_field=FloatField())
    ) / Value(POPULARITY_DAMPING)


class FilmQuerySet(models.QuerySet):
    def with_average_score(self) -> FilmQuerySet:
        """
        Annotates `average_score`, the mean of the film's review ratings.

        A subquery per film rather than a join and GROUP BY: grouping would
        aggregate every film before a page of them could be picked, where
        this only scores the films returned.
        """

        from reviews.models import Review

        scores = (
            Review.objects.filter(film=OuterRef("pk"))
            .values("film")
            .annotate(average=Avg("rating"))
            .values("average")
        )
        return self.annotate(average_score=Subquery(scores, output_field=FloatField()))

    def search(self, query: str) -> FilmQuerySet:
        """
        Filters to films matching `query` and orders them by `search_rank`.

        Matching: the query matches the full-text `search_vector` (title,
        original title, synopsis), or is trigram-similar to a word in the
        title, which tolerates typos such as "godfathr".

        Ranking: text relevance (full-text rank + title similarity + an
        exact-title bonus) times a popularity boost that grows with the log
        of TMDB's vote count, so "alien" puts Ridley Scott's Alien ahead of
        obscure namesakes without popularity drowning out relevance.
        """

        query = query.strip()
        if not query:
            return self

        # Titles are indexed with `simple` and synopses with `english`, so
        # match against both. `websearch` supports "quoted phrases" and -terms.
        search_query = SearchQuery(
            query, config="simple", search_type="websearch"
        ) | SearchQuery(query, config="english", search_type="websearch")

        relevance = (
            SearchRank(F("search_vector"), search_query)
            + TrigramWordSimilarity(query, "title")
            + Case(
                When(title__iexact=query, then=Value(SEARCH_EXACT_TITLE_BONUS)),
                When(
                    original_title__iexact=query, then=Value(SEARCH_EXACT_TITLE_BONUS)
                ),
                default=Value(0.0),
                output_field=FloatField(),
            )
        )
        return (
            self.filter(
                Q(search_vector=search_query) | Q(title__trigram_word_similar=query)
            )
            .annotate(search_rank=relevance * popularity_boost_expression())
            .order_by(
                F("search_rank").desc(),
                F("vote_count").desc(nulls_last=True),
                "title",
            )
        )
