from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from recommendations.tasks import refresh_user_recommendations

admin.site.unregister(User)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Django's User admin, plus recommendation actions."""

    actions = ["refresh_recommendations"]

    @admin.action(description="Refresh recommendations for selected users")
    def refresh_recommendations(self, request, queryset):
        user_ids = list(queryset.values_list("pk", flat=True))
        for user_id in user_ids:
            refresh_user_recommendations.delay(user_id)

        self.message_user(
            request,
            f"Queued recommendation refreshes for {len(user_ids)} "
            f"user{'' if len(user_ids) == 1 else 's'}.",
            messages.SUCCESS,
        )
