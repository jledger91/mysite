from rest_framework import mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from recommendations.engine import generate_recommendations
from recommendations.models import Recommendation
from recommendations.serializers import RecommendationSerializer


class RecommendationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    The signed-in user's film recommendations, best first. They're generated
    on first request and again whenever the user's reviews change; POST to
    `refresh/` to regenerate them now.
    """

    serializer_class = RecommendationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return (
            Recommendation.objects.filter(user=self.request.user).select_related("film")
            # FilmSerializer nests genres and credits, with each credit's
            # person: without these, each film costs a query per credit.
            .prefetch_related("film__genres", "film__credits__person")
        )

    def list(self, request: Request, *args, **kwargs) -> Response:
        if not self.get_queryset().exists():
            generate_recommendations(request.user)
        return super().list(request, *args, **kwargs)

    @action(detail=False, methods=["post"])
    def refresh(self, request: Request) -> Response:
        generate_recommendations(request.user)
        return super().list(request)
