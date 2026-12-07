from rest_framework import serializers

from films.serializers import FilmSerializer
from recommendations.models import Recommendation


class RecommendationSerializer(serializers.ModelSerializer):
    """Serializer for the Recommendation model."""

    film = FilmSerializer(read_only=True)

    class Meta:
        model = Recommendation
        fields = (
            "id",
            "user",
            "rank",
            "film",
            "strategy",
            "reason",
            "created_at",
        )
        read_only_fields = fields
