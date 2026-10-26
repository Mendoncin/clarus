from django.contrib import admin
from django.db import transaction

from .models import Document, DocumentFile
from .processing import dispatch_after_metadata_update


class DocumentFileInline(admin.StackedInline):
    model = DocumentFile
    fields = ("original_name", "content_type", "size", "created_at")
    readonly_fields = fields
    can_delete = False
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    inlines = [DocumentFileInline]
    list_display = ("name", "institution", "assistant", "status", "created_at")
    list_filter = ("institution", "assistant", "status")
    search_fields = ("name",)
    readonly_fields = (
        "status",
        "processing_error",
        "processed_at",
        "created_at",
        "updated_at",
    )
    exclude = ("processed_text",)

    def get_queryset(self, request):
        return super().get_queryset(request).defer("processed_text")

    def save_model(self, request, obj, form, change):
        if change:
            with transaction.atomic():
                obj.save(
                    update_fields=["name", "description", "assistant", "updated_at"]
                )
                dispatch_after_metadata_update(obj.pk)
        else:
            super().save_model(request, obj, form, change)

    def get_inline_instances(self, request, obj=None):
        if obj is None or not hasattr(obj, "file"):
            return []
        return super().get_inline_instances(request, obj)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "institution") if obj is not None else fields
