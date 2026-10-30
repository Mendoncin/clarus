from django import forms
from django.contrib.postgres.forms import SimpleArrayField

from .models import Assistant
from .widget_config import normalize_origins


class AssistantAdminForm(forms.ModelForm):
    # Preserve raw origin input just as the API does; validation must not silently
    # strip characters before the common security validator sees them.
    widget_allowed_origins = SimpleArrayField(
        forms.CharField(strip=False, max_length=300),
        required=False,
        max_length=10,
        help_text="Up to 10 exact HTTPS origins, separated by commas. Empty blocks framing.",
    )

    def clean_widget_allowed_origins(self):
        return normalize_origins(self.cleaned_data["widget_allowed_origins"])

    class Meta:
        model = Assistant
        fields = "__all__"
