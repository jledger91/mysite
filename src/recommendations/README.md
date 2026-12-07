# Recommendations

How each user's list of recommended films is built. To run the embedding flow
or refresh recommendations, see
[Recommendations](../../README.md#recommendations) in the main README.

- [Overview](#overview)
- [Film Embeddings](#film-embeddings)
  - [What Gets Embedded](#what-gets-embedded)
  - [Storage: pgvector](#storage-pgvector)
  - [Keeping Embeddings Fresh](#keeping-embeddings-fresh)
  - [Changing the Model](#changing-the-model)
- [The Content Recommender](#the-content-recommender)
- [Blending Recommenders](#blending-recommenders)
- [When Lists Are Refreshed](#when-lists-are-refreshed)
- [Adding a Recommender](#adding-a-recommender)


## Overview

| Module                     | Role                                                                  |
|----------------------------|-----------------------------------------------------------------------|
| `embeddings.py`            | Turns a film's text into a vector and finds films needing one.        |
| `flows.py`                 | Prefect flow that embeds new or changed films in batches.             |
| `recommenders/`            | One class per way of finding films: content, people, genre, popular. |
| `engine.py`                | Blends the recommenders' picks into each user's list.                 |
| `services.py`, `tasks.py`  | What callers call when ratings change, and the Celery tasks it queues. |


## Film Embeddings

An embedding is a vector that captures what a film is *about*, so films can
be compared by meaning rather than by shared words. Two films about a
heist gone wrong end up close together even if their synopses share no
vocabulary.

### What Gets Embedded

`film_document` builds one short text per film:

```
Heat (1995)
Genres: Action, Crime, Drama.
Obsessive master thief Neil McCauley leads a top-notch crew...
```

The [`all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
sentence-transformers model, run locally on the CPU, turns that text into
**384 float32 numbers**, scaled to length 1. Because every vector has length 1,
cosine similarity equals a plain dot product, so the Python code can use `@`.

Films without a synopsis are skipped: a title alone says little about a film.

### Storage: pgvector

Embeddings live in `FilmEmbedding`, one row per film (one-to-one, keyed by
`film_id`), in a pgvector `vector(384)` column of about 1.5 KB per film. They
sit in their own table so the model can be swapped and the table rebuilt
without touching `Film`.

pgvector lets Postgres answer "which films are nearest to this vector?"
directly:

- **Fast nearest-neighbour search.** An HNSW index (`m=16`,
  `ef_construction=64`, `vector_cosine_ops`) makes the lookup an approximate
  nearest-neighbour search rather than a scan of every film.
- **Filtering and joins in the same query.** Excluding films the user has
  seen and fetching `vote_count` happen in the same SQL query as the vector
  search. A separate vector store would need the exclusion list sent over and
  the results joined back to films.
- **One store.** Embeddings share the films' backups, transactions and
  migrations, and deleting a film deletes its embedding.

Brute force in numpy (store vectors in an `ArrayField`, load them all, compare)
would work for a small catalogue, but it costs memory and a full load per
request, and grows with the catalogue. With pgvector each request fetches
about 200 rows.

### Keeping Embeddings Fresh

Each `FilmEmbedding` stores a `source_hash`: an MD5 of the embedder's name and
the fields that were embedded (title, year, genres, synopsis).
`with_source_hash` computes the same hash in SQL, so `films_needing_embeddings`
finds films with a missing or stale embedding without loading every film into
Python.

> `film_document` (Python) and `with_source_hash` (SQL) must use the same
> fields. If you change what's embedded, change both.

The `embed_films` Prefect flow (`flows.py`) embeds stale films 256 at a time
until none are left, retrying a failed batch twice. Its deployment runs after
each TMDB sync flow completes (`serve_recommendation_flows`), one run at a
time. If it embedded anything, it queues `refresh_all_recommendations`.

### Changing the Model

The embedder is chosen in settings:

```python
RECOMMENDATIONS_EMBEDDER = "recommendations.embeddings.SentenceTransformerEmbedder"
RECOMMENDATIONS_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
```

Any class with a `name` and an `embed(texts) -> np.ndarray` method that returns
length-1 rows will do. A model with a different vector size also needs
`EMBEDDING_DIMENSIONS` changed and a migration for the column and index. The
model name is part of `source_hash`, so after a switch the next flow run
re-embeds every film.


## The Content Recommender

`recommenders/content.py` uses the embeddings to find films close to a user's
taste.

1. **Taste vector.** Each film the user rated contributes its embedding,
   weighted by `rating_weight`: 10 counts as +1, 5 as 0 and 2 as −0.6, so
   liked films pull and disliked ones push. The weighted sum is scaled back to
   length 1. If the user liked nothing, the recommender returns nothing:
   "opposite of what I dislike" isn't meaningful in embedding space.
2. **Nearest neighbours.** pgvector fetches the 200 films nearest the taste
   vector, excluding films the user has seen. HNSW normally returns at most
   `ef_search` rows (40 by default), and fewer once excluded rows are dropped,
   so the query raises `ef_search` to 200 and turns on `iterative_scan`.
3. **Rerank.** Each candidate's relevance is its similarity to the taste
   vector, multiplied by a small popularity boost: `1 + ln(1 + votes) / 10`.
   Film search uses the same boost; both take it from `films.querysets`.
   Maximal marginal relevance (MMR, λ = 0.75) then picks the list one film at
   a time, trading some relevance for variety, so one liked film can't fill
   the list with its sequels.
4. **Reason.** Each pick names the liked film that explains it most, and a
   second one if it explains at least half as much: "Because you rated Heat
   9/10".

Shapes along the way: each embedding and the taste vector are `(384,)`, the
candidate pool is `(200, 384)`, relevance is `(200,)`, and MMR's similarity
matrix is `(200, 200)`.


## Blending Recommenders

`engine.generate_recommendations` builds a user's list of 20 from
`recommenders.RECOMMENDERS`:

| Recommender | Finds                                                  | Weight      |
|-------------|--------------------------------------------------------|-------------|
| Content     | Films similar in meaning to those rated highly.        | 1.0         |
| People      | Films with cast and crew the user rates highly.        | 1.0         |
| Genre       | Well-rated films in the user's favourite genres.       | 0.5         |
| Popular     | Well-rated, widely seen films.                         | Fallback    |

The personal recommenders each propose three times the list length. Their
picks are merged by **reciprocal rank fusion**: a film scores the sum, over
the recommenders that propose it, of `weight / (60 + rank)`. Ranks are
combined, not raw scores, because each recommender scores on its own scale,
and films that several recommenders agree on rise to the top. The constant 60
stops any one recommender's top few picks from dominating.

Each pick keeps the strategy and reason of the recommender that contributed
most to its score. Fallback recommenders then fill any empty slots, for
example for a new user with no ratings. Films the user has reviewed or marked
as watched are never recommended.


## When Lists Are Refreshed

- **On a review change.** The review API and admin call
  `services.queue_refresh`, which queues `refresh_user_recommendations` for
  that user once the transaction commits.
- **On a Letterboxd import.** One refresh for the whole import, not one per
  review.
- **On watching a film.** `services.film_watched` deletes that film's
  recommendation at once, so it's never shown again, then queues a refresh
  to fill the gap.
- **After embedding.** When the flow embeds any films, it queues
  `refresh_all_recommendations`, which refreshes everyone who has written a
  review.
- **On request.** `POST /api/recommendations/refresh/`.

Each refresh replaces the user's `Recommendation` rows.

There are no model signals: each write path calls `services` itself, so its
side effects are visible where it's written. A new way of creating or
changing reviews must call `queue_refresh` too.


## Adding a Recommender

1. Subclass `Recommender` in a new module in `recommenders/` and implement
   `recommend(taste, exclude_ids, limit)`, returning `Candidate`s best first.
   Return none when there's nothing to go on. `taste` is a `UserTaste`: the
   user, their ratings and rating weights, and the films they've seen, read
   once per refresh and shared by every recommender.
2. Add a member to `Recommendation.Strategy` (and a migration) and set it as
   the class's `strategy`.
3. Set `weight` if it should count for more or less than 1, or
   `fallback = True` if it should only fill empty slots.
4. Add an instance to `RECOMMENDERS`.
