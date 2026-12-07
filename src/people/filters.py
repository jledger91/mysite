from django_filters import rest_framework as filters

from people.models import Person


class PersonFilter(filters.FilterSet):
    """FilterSet for the Person API endpoint."""

    name = filters.CharFilter("name", lookup_expr="icontains")

    class Meta:
        model = Person
        fields = ("name",)
