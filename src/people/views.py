from django.db.models import Prefetch
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets

from config.permissions import IsStaffOrReadOnly
from films.models import Credit
from people.filters import PersonFilter
from people.models import Person
from people.serializers import PersonSerializer


class PersonViewSet(viewsets.ReadOnlyModelViewSet):
    """People who work on films, with their credits, newest films first."""

    queryset = Person.objects.prefetch_related(
        Prefetch(
            "credits",
            queryset=Credit.objects.select_related("film").order_by(
                "-film__release_date", "role"
            ),
        )
    )
    serializer_class = PersonSerializer
    permission_classes = [IsStaffOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = PersonFilter
