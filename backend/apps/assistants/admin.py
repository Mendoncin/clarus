from django.contrib import admin

from .forms import AssistantAdminForm
from .models import Assistant


@admin.register(Assistant)
class AssistantAdmin(admin.ModelAdmin):
    form = AssistantAdminForm
    list_display = ("name", "institution", "is_active", "created_at")
    list_filter = ("institution", "is_active")
    search_fields = ("name",)
    readonly_fields = ("public_id", "created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "institution") if obj is not None else fields
