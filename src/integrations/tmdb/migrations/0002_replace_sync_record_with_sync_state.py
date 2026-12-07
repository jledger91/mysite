from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tmdb", "0001_initial"),
    ]

    operations = [
        migrations.DeleteModel(
            name="TmdbSyncRecord",
        ),
        migrations.CreateModel(
            name="TmdbSyncState",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("key", models.CharField(max_length=255, unique=True)),
                ("last_synced_date", models.DateField()),
            ],
        ),
    ]
