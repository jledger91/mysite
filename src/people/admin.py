from django.contrib import admin

from films.models import Credit
from people.models import Person


class PersonCreditInline(admin.TabularInline):
    model = Credit
    fields = ("film", "role", "character", "billing_order")
    raw_id_fields = ("film",)
    extra = 0


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    """Admin class for the Person model."""

    list_display = ("name", "popularity", "tmdb_id")
    search_fields = ("name",)
    readonly_fields = ("tmdb_id", "popularity")
    inlines = (PersonCreditInline,)
