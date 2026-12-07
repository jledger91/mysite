from rest_framework import mixins, permissions, viewsets
from rest_framework.parsers import MultiPartParser

from integrations.letterboxd.models import LetterboxdImport
from integrations.letterboxd.serializers import LetterboxdImportSerializer


class LetterboxdImportViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """The signed-in user's imports of their Letterboxd ratings."""

    serializer_class = LetterboxdImportSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser]

    def get_queryset(self):
        return LetterboxdImport.objects.filter(user=self.request.user)
