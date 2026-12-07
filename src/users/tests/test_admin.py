import pytest
from django.urls import reverse

from films.tests.factories import FilmFactory
from users.tests.factories import UserFactory

CHANGELIST_URL = reverse("admin:auth_user_changelist")


@pytest.mark.django_db
def test_refresh_recommendations_action_refreshes_only_selected_users(admin_client):
    selected = UserFactory(username="selected")
    unselected = UserFactory(username="unselected")
    old, new = FilmFactory(poster=None), FilmFactory(poster=None)
    for user in (selected, unselected):
        user.recommendations.create(film=old, rank=1, strategy="popular")
    # Only `new` qualifies as popular now.
    new.vote_count, new.vote_average = 5000, 8.0
    new.save()

    response = admin_client.post(
        CHANGELIST_URL,
        {"action": "refresh_recommendations", "_selected_action": [selected.pk]},
        follow=True,
    )

    assert response.status_code == 200
    assert "Queued recommendation refreshes for 1 user." in response.content.decode()
    assert list(selected.recommendations.values_list("film", flat=True)) == [new.pk]
    assert list(unselected.recommendations.values_list("film", flat=True)) == [old.pk]


@pytest.mark.django_db
def test_user_admin_still_lists_users(admin_client):
    UserFactory(username="someone")

    response = admin_client.get(CHANGELIST_URL)

    assert response.status_code == 200
    assert "someone" in response.content.decode()
