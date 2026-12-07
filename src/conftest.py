"""
Fixtures shared by every app's tests. pytest finds them by name, so tests
take them as arguments without importing anything.
"""

import pytest
from prefect.testing.utilities import prefect_test_harness

from users.tests.factories import UserFactory


@pytest.fixture
def user(db):
    return UserFactory()


@pytest.fixture
def staff(db):
    return UserFactory(is_staff=True)


@pytest.fixture
def admin(db):
    return UserFactory(is_superuser=True)


@pytest.fixture
def user_client(client, user):
    """A test client logged in as `user`."""

    client.force_login(user)
    return client


@pytest.fixture(scope="session")
def prefect_harness():
    """
    A throwaway Prefect server for the session. Not autouse, as it's slow to
    start: flow tests request it with
    `pytestmark = pytest.mark.usefixtures("prefect_harness")`.
    """

    with prefect_test_harness():
        yield
