from django.conf import settings
from rest_framework import serializers

from films.models import Credit, Film


class FilmCreditSerializer(serializers.ModelSerializer):
    """A credit, as listed on its film."""

    person_name = serializers.CharField(source="person.name", read_only=True)

    class Meta:
        model = Credit
        fields = ("person", "person_name", "role", "character", "billing_order")
        read_only_fields = fields


class TmdbImageField(serializers.CharField):
    """A TMDB image path, written as stored and read as a full URL."""

    def to_representation(self, value):
        return f"{settings.TMDB_IMAGE_BASE_URL}{value}" if value else None


class FilmSerializer(serializers.ModelSerializer):
    """Serializer for the Film model."""

    poster_url = TmdbImageField(allow_blank=True, allow_null=True, required=False)
    credits = FilmCreditSerializer(many=True, read_only=True)
    genres = serializers.SlugRelatedField(many=True, slug_field="name", read_only=True)
    average_score = serializers.FloatField(read_only=True)
    # Only present when the request searched (`?search=`).
    search_rank = serializers.FloatField(read_only=True)

    class Meta:
        model = Film
        fields = (
            "id",
            "title",
            "poster_url",
            "release_date",
            "duration",
            "synopsis",
            "rating",
            "genres",
            "credits",
            "average_score",
            "popularity",
            "vote_average",
            "vote_count",
            "search_rank",
        )
        read_only_fields = ("popularity", "vote_average", "vote_count")
