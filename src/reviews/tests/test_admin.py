from unittest import mock

import pytest
from django.urls import reverse

from reviews.tests.factories import ReviewFactory
from users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

CHANGELIST_URL = reverse("admin:reviews_review_changelist")


def test_bulk_deleting_reviews_refreshes_each_reviewer_once(
    admin_client, django_capture_on_commit_callbacks
):
    alice, bob, carol = (UserFactory(username=n) for n in ("alice", "bob", "carol"))
    reviews = [*ReviewFactory.create_batch(2, user=alice), ReviewFactory(user=bob)]
    ReviewFactory(user=carol)

    with (
        mock.patch(
            "recommendations.tasks.refresh_user_recommendations.delay"
        ) as refresh,
        django_capture_on_commit_callbacks(execute=True),
    ):
        response = admin_client.post(
            CHANGELIST_URL,
            {
                "action": "delete_selected",
                "_selected_action": [r.pk for r in reviews],
                "post": "yes",
            },
        )

    assert response.status_code == 302
    assert sorted(c.args[0] for c in refresh.call_args_list) == [alice.pk, bob.pk]
