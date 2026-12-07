from django.contrib import admin
from django.contrib.admin.views.main import ORDER_VAR

from films.models import Credit, Film, Genre


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    """Admin class for the Genre model."""

    list_display = ("name", "tmdb_id")
    readonly_fields = ("tmdb_id",)


class FilmCreditInline(admin.TabularInline):
    model = Credit
    fields = ("person", "role", "character", "billing_order")
    raw_id_fields = ("person",)
    extra = 0


@admin.register(Film)
class FilmAdmin(admin.ModelAdmin):
    """Admin class for the Film model."""

    list_display = (
        "title",
        "release_date",
        "duration",
        "rating",
        "vote_count",
        "popularity",
        "search_rank",
    )
    list_filter = ("rating", "genres", "has_synced_with_tmdb")
    filter_horizontal = ("genres",)
    inlines = (FilmCreditInline,)
    # Required for the admin to show its search box; the search itself is
    # done by `get_search_results`.
    search_fields = ("title",)
    search_help_text = (
        "Searches titles and synopses, tolerating typos, ranked by relevance "
        'and popularity. Supports "quoted phrases" and -exclusions.'
    )
    readonly_fields = (
        "tmdb_id",
        "popularity",
        "vote_average",
        "vote_count",
        "details_synced_at",
    )
    ordering = ("-release_date", "title")

    def get_search_results(self, request, queryset, search_term):
        results = queryset.search(search_term)
        if request.GET.get(ORDER_VAR):
            results = results.order_by(*queryset.query.order_by)
        return results, False

    @admin.display(description="Search rank")
    def search_rank(self, obj):
        rank = getattr(obj, "search_rank", None)
        return "-" if rank is None else f"{rank:.3f}"
