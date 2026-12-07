from __future__ import annotations

from django.contrib.postgres.search import (SearchQuery, SearchRank,
                                            TrigramWordSimilarity)
from django.db import models
from django.db.models import Case, F, FloatField, Q, Value, When
from django.db.models.functions import Coalesce, Ln

SEARCH_EXACT_TITLE_BONUS = 1.0
# Divisor for ln(1 + votes): ~37k votes (the most-voted films) gives a ~2x
# boost, 100 votes ~1.5x, none 1x.
SEARCH_POPULARITY_DAMPING = 10.0


class FilmQuerySet(models.QuerySet):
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
        popularity_boost = Value(1.0) + Ln(
            Value(1.0) + Coalesce(F("vote_count"), Value(0), output_field=FloatField())
        ) / Value(SEARCH_POPULARITY_DAMPING)

        return (
            self.filter(
                Q(search_vector=search_query) | Q(title__trigram_word_similar=query)
            )
            .annotate(search_rank=relevance * popularity_boost)
            .order_by(
                F("search_rank").desc(),
                F("vote_count").desc(nulls_last=True),
                "title",
            )
        )
