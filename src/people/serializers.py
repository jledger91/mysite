from rest_framework import serializers

from films.models import Credit
from people.models import Person


class PersonCreditSerializer(serializers.ModelSerializer):
    """A person's credit on a film, as listed on the person."""

    film_title = serializers.CharField(source="film.title", read_only=True)
    film_release_date = serializers.DateField(
        source="film.release_date", read_only=True
    )

    class Meta:
        model = Credit
        fields = ("film", "film_title", "film_release_date", "role", "character")
        read_only_fields = fields


class PersonSerializer(serializers.ModelSerializer):
    """Serializer for the Person model."""

    credits = PersonCreditSerializer(many=True, read_only=True)

    class Meta:
        model = Person
        fields = ("id", "name", "profile", "popularity", "credits")
        read_only_fields = fields
