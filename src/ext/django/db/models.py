from django.db import models


class TextChoices(models.TextChoices):
    """
    Django's TextChoices, for use as `choices=MyChoices.get_choices` on a
    field. Given a callable, migrations record a reference to it rather than
    the list of choices, so adding, removing or relabelling members doesn't
    need a migration.
    """

    @classmethod
    def get_choices(cls) -> list[tuple[str, str]]:
        return cls.choices
