from django.db.models.deletion import ProtectedError
from drf_spectacular.utils import (
    PolymorphicProxySerializer,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, viewsets
from rest_framework.exceptions import APIException
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin

from .models import Assistant
from .serializers import AssistantSerializer, MemberAssistantSerializer


class AssistantDeletionConflict(APIException):
    status_code = 409
    default_detail = "Assistant cannot be deleted while protected references remain."
    default_code = "assistant_deletion_conflict"


@extend_schema_view(
    list=extend_schema(
        description="Institution-scoped Assistant selection. Members receive only selection metadata; admins receive configuration, including system_prompt. Writes and public Widget configuration keep their established contracts.",
        responses=PolymorphicProxySerializer(
            component_name="AssistantRead",
            serializers=[AssistantSerializer, MemberAssistantSerializer],
            resource_type_field_name=None,
            many=True,
        ),
    ),
    retrieve=extend_schema(
        description="Role-aware read: system_prompt and administrative Widget settings are available only to institutional admins.",
        responses=PolymorphicProxySerializer(
            component_name="AssistantRead",
            serializers=[AssistantSerializer, MemberAssistantSerializer],
            resource_type_field_name=None,
        ),
    ),
)
class AssistantViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = AssistantSerializer
    permission_classes = [IsAuthenticated, HasActiveInstitution]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.request and self.request.method in SAFE_METHODS:
            if getattr(self.request.user, "role", "") == "member":
                return MemberAssistantSerializer
        return AssistantSerializer

    def get_permissions(self):
        permissions = super().get_permissions()
        if self.request.method not in SAFE_METHODS:
            permissions.append(IsInstitutionAdmin())
        return permissions

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Assistant.objects.none()
        return Assistant.objects.filter(
            institution_id=self.request.user.institution_id
        ).order_by("id")

    def perform_create(self, serializer):
        serializer.save(institution=self.request.user.institution)

    def perform_destroy(self, instance):
        try:
            super().perform_destroy(instance)
        except ProtectedError:
            raise AssistantDeletionConflict() from None
