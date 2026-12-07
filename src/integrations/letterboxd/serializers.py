from rest_framework import serializers

from integrations.letterboxd.exports import InvalidExport, read_upload
from integrations.letterboxd.models import LetterboxdImport
from integrations.letterboxd.tasks import queue_letterboxd_import


class LetterboxdImportSerializer(serializers.ModelSerializer):
    """
    Upload `file`, a Letterboxd export zip or its ratings.csv, to import the
    ratings as reviews. Poll the import until `status` is `completed`.
    """

    file = serializers.FileField(write_only=True)
    rating_count = serializers.SerializerMethodField()

    class Meta:
        model = LetterboxdImport
        fields = (
            "id",
            "file",
            "status",
            "rating_count",
            "imported_count",
            "skipped_count",
            "unmatched",
            "error",
            "created_at",
            "completed_at",
        )
        read_only_fields = tuple(f for f in fields if f != "file")

    def get_rating_count(self, job: LetterboxdImport) -> int:
        return len(job.ratings)

    def validate_file(self, file):
        try:
            return read_upload(file)
        except InvalidExport as e:
            raise serializers.ValidationError(str(e))

    def create(self, validated_data):
        return queue_letterboxd_import(
            self.context["request"].user, validated_data["file"]
        )
