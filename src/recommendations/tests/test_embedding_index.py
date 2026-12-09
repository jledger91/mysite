import pytest
from django.db import connection

from recommendations import embedding_index
from recommendations.embedding_index import _index_state as index_state
from recommendations.embedding_index import build_index, drop_index, worth_rebuilding
from recommendations.tests.helpers import SPACE, embed_all, make_film

# Concurrent index builds can't run inside the test's transaction.
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def restore_index():
    yield
    build_index()


class TestWorthRebuilding:
    def test_depends_on_the_share_of_existing_embeddings(self, monkeypatch):
        monkeypatch.setattr(embedding_index, "REBUILD_FRACTION", 0.5)
        for i in range(4):
            make_film(SPACE, f"space {i}")
        embed_all()

        assert not worth_rebuilding(2)
        assert worth_rebuilding(3)

    def test_never_for_nothing(self):
        assert not worth_rebuilding(0)


@pytest.mark.usefixtures("restore_index")
class TestDropAndBuild:
    def test_drops_then_builds(self):
        assert drop_index()
        assert index_state() is None

        assert build_index()
        assert index_state() is True

    def test_each_does_nothing_when_already_done(self):
        assert not build_index()

        drop_index()
        assert not drop_index()

    def test_build_replaces_an_invalid_index(self):
        # As a failed concurrent build leaves it.
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE pg_index SET indisvalid = false"
                " WHERE indexrelid = %s::regclass",
                [embedding_index.INDEX_NAME],
            )
        assert index_state() is False

        assert build_index()
        assert index_state() is True

    def test_build_resets_the_session_settings(self):
        drop_index()
        build_index()

        with connection.cursor() as cursor:
            cursor.execute("SHOW maintenance_work_mem")
            assert cursor.fetchone()[0] != embedding_index.BUILD_MEMORY
