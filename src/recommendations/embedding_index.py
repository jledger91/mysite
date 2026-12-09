"""
The HNSW index on film embeddings, which big embedding runs drop and rebuild.

Postgres updates the index as each embedding is saved. That costs about 7 ms a
film, and it competes with the encoder for CPU. Building the index afresh
costs about 0.5 ms a film, but over the whole table. So when a run embeds
more than a few percent of films (a new model, say), it's quicker to drop the
index first and build it again afterwards. Recommendations still work
meanwhile, just slower: Postgres compares against every embedding instead.
"""

from __future__ import annotations

from django.db import connection

from recommendations.models import FilmEmbedding

INDEX_NAME = "film_embedding_hnsw"

# Drop the index when a run embeds more than this share of existing
# embeddings: roughly where the rebuild becomes cheaper than the updates.
REBUILD_FRACTION = 0.07

# A parallel build keeps the graph in shared memory, so this must fit within
# the postgres service's `shm_size`. A graph that outgrows it still builds,
# only more slowly.
BUILD_MEMORY = "2GB"
BUILD_WORKERS = 7


def worth_rebuilding(films_to_embed: int) -> bool:
    return films_to_embed > REBUILD_FRACTION * FilmEmbedding.objects.count()


def drop_index() -> bool:
    """Drops the index if it's there, and returns whether it was."""

    if _index_state() is None:
        return False

    with connection.schema_editor(atomic=False) as editor:
        editor.remove_index(FilmEmbedding, _index(), concurrently=True)
    return True


def build_index() -> bool:
    """
    Builds the index if it's missing, or if a failed build left it invalid,
    and returns whether it built.
    """

    state = _index_state()
    if state:
        return False
    if state is False:
        drop_index()

    with connection.cursor() as cursor:
        cursor.execute(f"SET maintenance_work_mem = '{BUILD_MEMORY}'")
        cursor.execute(f"SET max_parallel_maintenance_workers = {BUILD_WORKERS}")
    try:
        with connection.schema_editor(atomic=False) as editor:
            editor.add_index(FilmEmbedding, _index(), concurrently=True)
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET maintenance_work_mem")
            cursor.execute("RESET max_parallel_maintenance_workers")
    return True


def _index():
    return next(i for i in FilmEmbedding._meta.indexes if i.name == INDEX_NAME)


def _index_state() -> bool | None:
    """True if the index is valid, False if invalid, None if missing."""

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT i.indisvalid
            FROM pg_index i
            JOIN pg_class c ON c.oid = i.indexrelid
            WHERE c.relname = %s
            """,
            [INDEX_NAME],
        )
        row = cursor.fetchone()
    return row[0] if row else None
