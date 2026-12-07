from django.contrib import admin

from recommendations.services import queue_refresh
from reviews.models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    """Admin class for the Review model."""

    list_display = (
        "user",
        "film",
        "rating",
        "date_submitted",
    )

    # A new, changed or deleted rating changes the user's taste.

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        queue_refresh(obj.user_id)

    def delete_model(self, request, obj):
        user_id = obj.user_id
        super().delete_model(request, obj)
        queue_refresh(user_id)

    def delete_queryset(self, request, queryset):
        user_ids = set(queryset.values_list("user_id", flat=True))
        super().delete_queryset(request, queryset)
        for user_id in user_ids:
            queue_refresh(user_id)
