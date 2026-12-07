from django.contrib import admin

from recommendations.models import FilmEmbedding, Recommendation


@admin.register(Recommendation)
class RecommendationAdmin(admin.ModelAdmin):
    """Admin class for the Recommendation model."""

    list_display = ("user", "rank", "film", "strategy", "reason", "created_at")
    list_filter = ("strategy",)
    search_fields = ("user__username", "film__title")
    raw_id_fields = ("film",)


@admin.register(FilmEmbedding)
class FilmEmbeddingAdmin(admin.ModelAdmin):
    """Admin class for the FilmEmbedding model."""

    list_display = ("film", "updated_at")
    search_fields = ("film__title",)
    fields = ("film", "source_hash", "updated_at")
    readonly_fields = fields
