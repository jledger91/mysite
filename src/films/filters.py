from django.contrib.auth.models import User
from django_filters import rest_framework as filters
from django_filters.widgets import QueryArrayWidget

from films.models import Credit, Film, Genre
from people.models import Person


class FilmFilter(filters.FilterSet):
    """FilterSet for the Film API endpoint."""

    search = filters.CharFilter(
        method="filter_search",
        label="Search titles and synopses, ranked by relevance and popularity",
    )
    title = filters.CharFilter("title", lookup_expr="icontains")
    release_date = filters.DateFilter("release_date", lookup_expr="contains")
    released_before = filters.DateFilter("release_date", lookup_expr="lte")
    released_after = filters.DateFilter("release_date", lookup_expr="gte")
    duration = filters.DurationFilter("duration")
    min_duration = filters.DurationFilter("duration", lookup_expr="gte")
    max_duration = filters.DurationFilter("duration", lookup_expr="lte")
    synopsis = filters.CharFilter("synopsis", lookup_expr="icontains")
    genre = filters.ModelMultipleChoiceFilter(
        to_field_name="name",
        queryset=Genre.objects.all(),
        label="Genre name. Repeatable; films matching any are returned.",
        method="filter_genre",
    )
    rating = filters.MultipleChoiceFilter(
        "rating",
        choices=Film.Rating.choices,
        lookup_expr="exact",
    )
    exclude_rating = filters.MultipleChoiceFilter(
        "rating",
        choices=Film.Rating.choices,
        lookup_expr="exact",
        exclude=True,
    )
    average_score = filters.NumberFilter(
        "average_score",
        label="Average score",
        lookup_expr="exact",
    )
    average_score_floor = filters.NumberFilter(
        "average_score",
        label="Average score starts with",
        lookup_expr="startswith",
    )
    max_average_score = filters.NumberFilter(
        "average_score",
        label="Average score is less than or equal to",
        lookup_expr="lte",
    )
    min_average_score = filters.NumberFilter(
        "average_score",
        label="Average score is greater than or equal to",
        lookup_expr="gte",
    )
    person = filters.ModelMultipleChoiceFilter(
        queryset=Person.objects.all(),
        label="Person ID. Repeatable; films crediting any are returned.",
        method="filter_person",
        # A text box: the default select would list every person in the
        # browsable API's filter form, which is most of a 45 MB page.
        widget=QueryArrayWidget,
    )
    role = filters.ChoiceFilter(
        choices=Credit.Role.choices,
        label="Role. With `person`, films where that person had this role.",
        method="filter_role",
    )
    reviewed_by = filters.ModelChoiceFilter(
        "review__user",
        label="Reviewed by",
        queryset=User.objects.all(),
    )
    ordering = filters.OrderingFilter(
        fields=[
            ("title", "title_asc"),
            ("-title", "title_desc"),
            ("release_date", "release_date_asc"),
            ("-release_date", "release_date_desc"),
            ("duration", "duration_asc"),
            ("-duration", "duration_desc"),
            # TODO: This currently just orders by character. Ideally, it
            #  wants to order like so: (U, PG, 12A, 12, 15, 18,)
            ("rating", "rating_asc"),
            ("-rating", "rating_desc"),
            ("average_score", "average_score_asc"),
            ("-average_score", "average_score_desc"),
        ]
    )

    # These filter through a subquery: a join would repeat a film once per
    # match (each of its genres asked for, or someone who wrote and directed
    # it), and removing the repeats means comparing every matching film.
    def filter_genre(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            pk__in=Film.genres.through.objects.filter(genre__in=value).values("film_id")
        )

    def filter_person(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            pk__in=Credit.objects.filter(person__in=value).values("film_id")
        )

    def filter_role(self, queryset, name, value):
        # Match role and person on the same credit, not across two.
        people = self.form.cleaned_data.get("person")
        credits = Credit.objects.filter(role=value)
        if people:
            credits = credits.filter(person__in=people)
        return queryset.filter(pk__in=credits.values("film_id"))

    def filter_search(self, queryset, name, value):
        # Results come back ranked; an explicit `ordering` param still wins
        # because the ordering filter is applied afterwards.
        return queryset.search(value)
