import logging

from django.db import IntegrityError, transaction
from django.http import FileResponse
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin

from .file_validation import DocumentFileUploadSerializer, FilenameLengthHandler
from .models import Document, DocumentFile
from .serializers import DocumentFileSerializer, DocumentSerializer
from .signals import delete_blob

logger = logging.getLogger(__name__)


class FileContentNegotiation(DefaultContentNegotiation):
    def select_renderer(self, request, renderers, format_suffix=None):
        if request.method in ("GET", "HEAD"):
            return renderers[0], renderers[0].media_type
        return super().select_renderer(request, renderers, format_suffix)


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
        return (
            Document.objects.select_related("file")
            .filter(institution_id=self.request.user.institution_id)
            .order_by("id")
        )

    def perform_create(self, serializer):
        serializer.save(institution=self.request.user.institution)

    def initialize_request(self, request, *args, **kwargs):
        if self.action_map.get(request.method.lower()) == "upload_file":
            request.upload_handlers.insert(0, FilenameLengthHandler(request))
        return super().initialize_request(request, *args, **kwargs)

    @action(
        detail=True,
        methods=["get"],
        url_path="file",
        parser_classes=[MultiPartParser],
        serializer_class=DocumentFileUploadSerializer,
        content_negotiation_class=FileContentNegotiation,
    )
    def file(self, request, pk=None):
        document = self.get_object()
        attached = getattr(document, "file", None)
        if attached is None:
            return self.no_file()
        try:
            stream = attached.file.open("rb")
        except FileNotFoundError:
            logger.error("Document file blob missing for Document %s.", document.pk)
            return Response(
                {"detail": "Stored file is unavailable.", "code": "file_blob_missing"},
                status=404,
            )
        response = FileResponse(
            stream,
            as_attachment=True,
            filename=attached.original_name,
            content_type=attached.content_type,
        )
        response["Cache-Control"] = "private, no-store"
        return response

    @file.mapping.post
    def upload_file(self, request, pk=None):
        document = self.get_object()
        # Trigger normal parser selection even when a lifecycle conflict exists.
        serializer = self.get_serializer(data=request.data)
        if document.status != Document.Status.PENDING:
            return self.file_conflict()
        if getattr(document, "file", None) is not None:
            return self.file_conflict()
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data["file"]
        attached = DocumentFile(
            document=document,
            original_name=serializer.original_name,
            content_type=serializer.canonical_content_type,
            size=upload.size,
        )
        field = attached.file.field
        storage = attached.file.storage
        # Own the UUID key before writing: FieldFile.save() only exposes the
        # stored name after success. Resolve existing names before attempting IO.
        attempted_name = storage.get_available_name(
            field.generate_filename(attached, attached.original_name),
            max_length=field.max_length,
        )
        try:
            stored_name = storage.save(
                attempted_name, upload, max_length=field.max_length
            )
        except OSError:
            logger.exception(
                "Document file storage write failed: document_id=%s storage_key=%s",
                document.pk,
                attempted_name,
                extra={"document_id": document.pk, "storage_key": attempted_name},
            )
            delete_blob(storage, attempted_name, document_id=document.pk)
            return Response(
                {
                    "detail": "File storage is unavailable.",
                    "code": "storage_unavailable",
                },
                status=503,
            )
        # Assign the returned key as an already stored file, avoiding a second
        # physical write when inserting the model. It may differ after a collision.
        attached.file = stored_name
        try:
            with transaction.atomic():
                attached.save(force_insert=True)
        except Exception as error:
            delete_blob(storage, stored_name, document_id=document.pk)
            if isinstance(error, IntegrityError):
                return self.file_conflict()
            raise
        return Response(DocumentFileSerializer(attached).data, status=201)

    @file.mapping.delete
    def delete_file(self, request, pk=None):
        document = self.get_object()
        if document.status != Document.Status.PENDING:
            return self.file_conflict()
        attached = getattr(document, "file", None)
        if attached is None:
            return self.no_file()
        attached.delete()
        return Response(status=204)

    @staticmethod
    def no_file():
        return Response(
            {"detail": "Document has no attached file.", "code": "file_not_found"},
            status=404,
        )

    @staticmethod
    def file_conflict():
        return Response(
            {
                "detail": "File operation conflicts with current state.",
                "code": "file_conflict",
            },
            status=409,
        )
