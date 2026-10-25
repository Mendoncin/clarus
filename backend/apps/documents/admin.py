from django.contrib import admin

from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("name", "institution", "assistant", "status", "created_at")
    list_filter = ("institution", "assistant", "status")
    search_fields = ("name",)
    readonly_fields = ("status", "created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "institution") if obj is not None else fields
