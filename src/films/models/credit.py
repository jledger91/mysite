from django.db import models

from ext.django.db.models import TextChoices


class Credit(models.Model):
    """A person's role on a film. One person can hold several roles on a film."""

    class Role(TextChoices):
        ACTOR = "actor", "Actor"
        DIRECTOR = "director", "Director"
        WRITER = "writer", "Writer"
        PRODUCER = "producer", "Producer"
        COMPOSER = "composer", "Composer"
        CINEMATOGRAPHER = "cinematographer", "Cinematographer"
        EDITOR = "editor", "Editor"

    film = models.ForeignKey(
        "films.Film", on_delete=models.CASCADE, related_name="credits"
    )
    person = models.ForeignKey(
        "people.Person", on_delete=models.CASCADE, related_name="credits"
    )
    role = models.CharField(max_length=20, choices=Role.get_choices)
    character = models.CharField(
        max_length=300, blank=True, default="", help_text="Actors only."
    )
    billing_order = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Actors only; 0 is top-billed."
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["film", "person", "role"], name="unique_film_person_role"
            )
        ]
        ordering = ("film", "role", "billing_order", "pk")

    def __str__(self):
        return f"{self.person} ({self.get_role_display()}) in {self.film}"
