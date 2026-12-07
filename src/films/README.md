# Films

How film search works. Search is `FilmQuerySet.search` (`querysets.py`), used
by the API's `?search=` filter (`filters.py`) and the admin's search box
(`admin.py`).

- [Overview](#overview)
- [GIN Indexes](#gin-indexes)
  - [Full Text: `film_search_vector_gin`](#full-text-film_search_vector_gin)
  - [Trigrams: `film_title_trgm_gin`](#trigrams-film_title_trgm_gin)
- [Matching](#matching)
- [Ranking](#ranking)
- [Limitations](#limitations)
- [Checking the Indexes Are Used](#checking-the-indexes-are-used)


## Overview

Search needs two kinds of match:

- **Words**, anywhere in the title, original title or synopsis, with English
  stemming in the synopsis: "heists" finds "heist".
- **Near misses** in the title, for typos: "godfathr" finds "The Godfather".

Each has its own GIN index on `Film`, so both are fast. Ranking then orders
the matches by relevance and popularity.


## GIN Indexes

GIN (Generalized Inverted Index) works like the index at the back of a book.
A normal B-tree index stores one value per row. A GIN index splits each
value into pieces and maps every piece to the rows that contain it, so one
row appears under many pieces. To answer a query, Postgres looks up each
piece, merges the lists of rows, and reads only the rows that matched.

That suits search, where one column holds many searchable pieces: words for
full text, three-character chunks for trigrams.

### Full Text: `film_search_vector_gin`

`search_vector` is a `tsvector` (a list of normalised words, each tagged
with its positions and a weight), built from three fields:

| Field            | Config    | Weight | Why                                                         |
|------------------|-----------|--------|-------------------------------------------------------------|
| `title`          | `simple`  | A      | No stemming or stop words, so titles like "It" or "Us" match. |
| `original_title` | `simple`  | A      | As above.                                                   |
| `synopsis`       | `english` | C      | Stemmed, with stop words like "the" dropped.                |

It's a stored generated column (`GeneratedField(db_persist=True)`): Postgres
builds it when a film is written, not when it's searched. The index is on that
column, so queries use it simply by filtering on `search_vector`. An index on
an expression instead would only be used when a query repeated the
expression exactly.

> `SEARCH_VECTOR` in `models/film.py` defines the column. Changing it needs a
> migration, which rebuilds the column and its index.

### Trigrams: `film_title_trgm_gin`

The [`pg_trgm`](https://www.postgresql.org/docs/current/pgtrgm.html)
extension (enabled by `TrigramExtension()` in migration `0005_search`) splits
text into three-character chunks: "godfather" becomes `god`, `odf`, `dfa` and
so on. Two strings that share most of their chunks are similar, even if one
has a typo.

The index uses the `gin_trgm_ops` operator class, which indexes `title` by its
trigrams and supports pg_trgm's similarity operators.


## Matching

```python
search_query = (
    SearchQuery(query, config="simple", search_type="websearch")
    | SearchQuery(query, config="english", search_type="websearch")
)

films.filter(
    Q(search_vector=search_query)              # search_vector @@ query
    | Q(title__trigram_word_similar=query)     # title %> query
)
```

- **Full text.** The query is parsed twice, once per config, because titles
  are indexed with `simple` and synopses with `english`. `websearch` syntax
  allows `"quoted phrases"` and `-excluded` words.
- **Trigrams.** `trigram_word_similar` matches when the query is close to
  some word, or run of words, in the title, rather than the whole title. So
  "godfathr" matches "The Godfather Part II". The cut-off is pg_trgm's
  `word_similarity_threshold` (0.6 by default).

Postgres can scan each index separately and merge the hits with a bitmap OR,
so finding matches never needs a full scan of `films_film`.


## Ranking

Ranking isn't indexed: it runs on the films that matched. Each film's
`search_rank` is:

```
(SearchRank + TrigramWordSimilarity + exact-title bonus) * popularity boost
```

- **`SearchRank`** scores the full-text match. Weight A (titles) counts for more
  than weight C (synopsis).
- **`TrigramWordSimilarity`** adds how close the query is to a word in the
  title, from 0 to 1.
- **Exact-title bonus.** Adds 1.0 when the query equals the title or original
  title, ignoring case.
- **Popularity boost.** `1 + ln(1 + vote_count) / 10`: no votes gives 1x,
  about 100 votes 1.5x, about 37,000 votes (the most-voted films) 2x. So
  "alien" puts Ridley Scott's *Alien* ahead of obscure namesakes, without
  popularity outweighing relevance.

Ties are broken by `vote_count`, then title.


## Limitations

- **Broad queries cost more.** Every match is ranked before the results are
  sorted and paginated. A query like "the" matches many titles, because the
  `simple` config keeps stop words.
- **Typo tolerance covers `title` only.** `original_title` has no trigram
  index, so a misspelled original title won't match.
- **Very short queries** produce few trigrams, so they match loosely or not at
  all.
- **Writes cost more.** Every insert or update rebuilds `search_vector` and
  updates both indexes, and GIN is slower to update than a B-tree. Large TMDB
  syncs pay for this at write time, not search time.


## Checking the Indexes Are Used

In `make shell` (or the Django shell):

```python
from films.models import Film

print(Film.objects.search("godfathr").explain(analyze=True))
```

Look for `Bitmap Index Scan on film_search_vector_gin` and
`Bitmap Index Scan on film_title_trgm_gin` under a `BitmapOr`. On a small
table Postgres may choose a sequential scan instead, because it's cheaper
there; that's expected.
