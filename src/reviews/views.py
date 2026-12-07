from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import permissions, viewsets

from config.permissions import IsOwnerOrReadOnly, IsStaffAndIsDelete, IsSuperuser
from recommendations.services import queue_refresh
from reviews.filters import ReviewFilter
from reviews.models import Review
from reviews.serializers import ReviewSerializer


class ReviewViewSet(viewsets.ModelViewSet):
    """View set for the Review model."""

    queryset = Review.objects.all()
    serializer_class = ReviewSerializer
    permission_classes = [
        (permissions.IsAuthenticatedOrReadOnly)
        & (IsStaffAndIsDelete | IsOwnerOrReadOnly | IsSuperuser)
    ]
    filter_backends = [DjangoFilterBackend]
    filterset_class = ReviewFilter

    # A new, changed or deleted rating changes the user's taste.

    def perform_create(self, serializer):
        review = serializer.save()
        queue_refresh(review.user_id)

    def perform_update(self, serializer):
        review = serializer.save()
        queue_refresh(review.user_id)

    def perform_destroy(self, instance):
        user_id = instance.user_id
        instance.delete()
        queue_refresh(user_id)
