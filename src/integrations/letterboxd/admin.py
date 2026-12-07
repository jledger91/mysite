from django import forms
from django.contrib import admin

from integrations.letterboxd.exports import InvalidExport, read_upload
from integrations.letterboxd.models import LetterboxdImport
from integrations.letterboxd.tasks import queue_letterboxd_import

RESULT_FIELDS = (
    "user",
    "status",
    "ratings",
    "imported_count",
    "skipped_count",
    "unmatched",
    "error",
    "created_at",
    "completed_at",
)


class LetterboxdImportUploadForm(forms.ModelForm):
    """Uploads a Letterboxd export to import for a user."""

    file = forms.FileField(
        help_text="A Letterboxd export zip, or the ratings.csv inside it."
    )

    class Meta:
        model = LetterboxdImport
        fields = ("user",)

    def clean_file(self):
        try:
            return read_upload(self.cleaned_data["file"])
        except InvalidExport as e:
            raise forms.ValidationError(str(e))


@admin.register(LetterboxdImport)
class LetterboxdImportAdmin(admin.ModelAdmin):
    """
    Admin class for the LetterboxdImport model. "Add" uploads an export
    for a user; imports are view-only once made.
    """

    list_display = (
        "user",
        "status",
        "imported_count",
        "skipped_count",
        "created_at",
        "completed_at",
    )
    list_filter = ("status",)
    search_fields = ("user__username",)
    autocomplete_fields = ("user",)

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = LetterboxdImportUploadForm
            kwargs["fields"] = ("user", "file")
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        return ("user", "file") if obj is None else RESULT_FIELDS

    def get_readonly_fields(self, request, obj=None):
        return () if obj is None else RESULT_FIELDS

    def has_change_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        queue_letterboxd_import(obj.user, form.cleaned_data["file"], job=obj)
