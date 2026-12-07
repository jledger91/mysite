from django.db import models

from ext.django.db.models import TextChoices


class Colour(TextChoices):
    RED = "red", "Red"
    BLUE = "blue", "Blue"


def test_get_choices_returns_the_choices():
    assert Colour.get_choices() == [("red", "Red"), ("blue", "Blue")]


def test_fields_deconstruct_to_a_reference_not_the_choices():
    field = models.CharField(max_length=10, choices=Colour.get_choices)

    _, _, _, kwargs = field.deconstruct()

    assert kwargs["choices"] == Colour.get_choices
    assert field.choices == [("red", "Red"), ("blue", "Blue")]
