from django.contrib import admin
from django.utils import timezone

from .models import Institution


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")
    actions = ("deactivate_institutions",)

    @admin.action(
        description="Deactivate selected institutions", permissions=["change"]
    )
    def deactivate_institutions(self, request, queryset):
        queryset.update(is_active=False, updated_at=timezone.now())

    def has_delete_permission(self, request, obj=None):
        return False
