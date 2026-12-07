from rest_framework import serializers

from films.models import Film


class FilmSerializer(serializers.ModelSerializer):
    """Serializer for the Film model."""

    genres = serializers.SlugRelatedField(many=True, slug_field="name", read_only=True)
    average_score = serializers.FloatField(read_only=True)
    # Only present when the request searched (`?search=`).
    search_rank = serializers.FloatField(read_only=True)

    class Meta:
        model = Film
        fields = (
            "id",
            "title",
            "poster",
            "release_date",
            "duration",
            "synopsis",
            "rating",
            "genres",
            "average_score",
            "popularity",
            "vote_average",
            "vote_count",
            "search_rank",
        )
        read_only_fields = ("popularity", "vote_average", "vote_count")
