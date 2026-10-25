from rest_framework import mixins, viewsets
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin

from .models import Document
from .serializers import DocumentSerializer


class DocumentViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = DocumentSerializer
    permission_classes = [IsAuthenticated, HasActiveInstitution]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_permissions(self):
        permissions = super().get_permissions()
        if self.request.method not in SAFE_METHODS:
            permissions.append(IsInstitutionAdmin())
        return permissions

    def get_queryset(self):
        return Document.objects.filter(
            institution_id=self.request.user.institution_id
        ).order_by("id")

    def perform_create(self, serializer):
        serializer.save(institution=self.request.user.institution)
