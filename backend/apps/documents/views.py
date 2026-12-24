import logging

from config.observability.events import emit, exception_fields
from django.db import IntegrityError, transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin

from .file_validation import (
    DocumentFileUploadSerializer,
    DocumentMultipartParser,
    FilenameLengthHandler,
)
from .models import CLEAR_RECOVERY, Document, DocumentFile
from .processing import (
    ProcessingPublication,
    dispatch_after_commit,
    reset_for_processing,
)
from .s3_storage import upload_digest
from .serializers import DocumentFileSerializer, DocumentSerializer
from .signals import delete_blob
from .source_storage import attach_remote, is_remote, open_source, selected_s3

logger = logging.getLogger(__name__)
PUBLICATION_HEADER = "X-Clarus-Task-Publication"
PUBLICATION_HEADER_SCHEMA = OpenApiParameter(
    PUBLICATION_HEADER,
    str,
    location=OpenApiParameter.HEADER,
    enum=["published", "unconfirmed", "deferred"],
    response=[201, 202, 503],
    description="Status of the post-commit task publication. Published means the producer received confirmation.",
)

FILE_ERRORS = {
    400: OpenApiResponse(description="Standard field validation errors."),
    401: OpenApiResponse(description="Valid Token authentication required."),
    403: OpenApiResponse(
        description="Active Institution and admin role for writes required."
    ),
    404: OpenApiResponse(
        description="Document or file unavailable; existing Document error codes apply."
    ),
    409: OpenApiResponse(
        description="file_conflict: file lifecycle conflicts with operation."
    ),
    429: OpenApiResponse(
        description="User rate limit exceeded; Retry-After when available."
    ),
}


class FileContentNegotiation(DefaultContentNegotiation):
    def select_renderer(self, request, renderers, format_suffix=None):
        if request.method in ("GET", "HEAD"):
            return renderers[0], renderers[0].media_type
        return super().select_renderer(request, renderers, format_suffix)


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("status", str, enum=Document.Status.values),
            OpenApiParameter("assistant", int),
        ],
        responses={
            200: DocumentSerializer(many=True),
            400: OpenApiResponse(
                description="Filtros inválidos: status real ou ID inteiro positivo de 64 bits necessário."
            ),
        },
    )
)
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
        if getattr(self, "swagger_fake_view", False):
            return Document.objects.none()
        queryset = (
            Document.objects.select_related("file")
            .defer("processed_text")
            .filter(institution_id=self.request.user.institution_id)
            .order_by("id")
        )

        if self.action == "list":
            if "status" in self.request.query_params:
                status = self.request.query_params["status"]
                if status not in Document.Status.values:
                    raise serializers.ValidationError(
                        {"status": "Estado de Documento inválido."}
                    )
                queryset = queryset.filter(status=status)
            if "assistant" in self.request.query_params:
                value = self.request.query_params["assistant"]
                if (
                    len(value) > 19
                    or not value.isascii()
                    or not value.isdecimal()
                    or not 1 <= int(value) <= 2**63 - 1
                ):
                    raise serializers.ValidationError(
                        {"assistant": "Informe um ID inteiro positivo válido."}
                    )
                queryset = queryset.filter(assistant_id=int(value))
        return queryset

    def perform_create(self, serializer):
        serializer.save(institution=self.request.user.institution)

    @extend_schema(
        request=None,
        parameters=[PUBLICATION_HEADER_SCHEMA],
        responses={
            202: DocumentSerializer,
            **FILE_ERRORS,
            503: OpenApiResponse(
                description="task_publication_unconfirmed. PostgreSQL has already committed the processing request."
            ),
        },
    )
    @action(detail=True, methods=["post"])
    def process(self, request, pk=None):
        document = self.get_object()
        publication = ProcessingPublication()
        try:
            identity = reset_for_processing(document.pk, publication=publication)
        except Document.DoesNotExist:
            raise NotFound() from None
        if identity is None:
            return self.no_file()
        emit(
            "document.admin_recovery",
            component="documents",
            outcome="success",
            institution_id=document.institution_id,
            document_id=document.pk,
            actor_id=request.user.pk,
        )
        headers = {PUBLICATION_HEADER: publication.status}
        if publication.status == "unconfirmed":
            return Response(
                {
                    "detail": "Processing task publication could not be confirmed.",
                    "code": "task_publication_unconfirmed",
                },
                status=503,
                headers=headers,
            )
        return Response(
            self.get_serializer(self.get_object()).data, status=202, headers=headers
        )

    def locked_document(self, document):
        # Drop the nullable file join before locking (PostgreSQL cannot lock
        # the nullable side of an outer join). Preserve institutional scoping.
        return get_object_or_404(
            self.get_queryset()
            .select_related(None)
            .only("pk", "status", "processing_generation")
            .select_for_update(),
            pk=document.pk,
        )

    def initialize_request(self, request, *args, **kwargs):
        if self.action_map.get(request.method.lower()) == "upload_file":
            request.upload_handlers.insert(0, FilenameLengthHandler(request))
        return super().initialize_request(request, *args, **kwargs)

    @extend_schema(
        responses={
            **{
                (200, media_type): OpenApiResponse(
                    response=OpenApiTypes.BINARY,
                    description="Binary file content. Content-Type is selected from "
                    "the stored DocumentFile MIME metadata.",
                )
                for media_type in (
                    "application/pdf",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "text/plain",
                )
            },
            **FILE_ERRORS,
            503: OpenApiResponse(
                description="storage_unavailable: file storage is unavailable."
            ),
        }
    )
    @action(
        detail=True,
        methods=["get"],
        url_path="file",
        parser_classes=[DocumentMultipartParser],
        serializer_class=DocumentFileUploadSerializer,
        content_negotiation_class=FileContentNegotiation,
    )
    def file(self, request, pk=None):
        document = self.get_object()
        attached = getattr(document, "file", None)
        if attached is None:
            return self.no_file()
        try:
            stream = open_source(attached, document.institution_id)
        except FileNotFoundError as error:
            if not is_remote(attached):
                emit(
                    "storage.failure",
                    component="documents",
                    outcome="failure",
                    level="ERROR",
                    logger=logger,
                    legacy_message="Document file blob missing",
                    document_id=document.pk,
                    institution_id=document.institution_id,
                    error_code="file_missing",
                    **exception_fields(error),
                )
            return Response(
                {"detail": "Stored file is unavailable.", "code": "file_blob_missing"},
                status=404,
            )
        except OSError:
            return self.storage_unavailable()
        response = FileResponse(
            stream,
            as_attachment=True,
            filename=attached.original_name,
            content_type=attached.content_type,
        )
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(
        request={"multipart/form-data": DocumentFileUploadSerializer},
        parameters=[PUBLICATION_HEADER_SCHEMA],
        responses={
            201: DocumentFileSerializer,
            **FILE_ERRORS,
            503: OpenApiResponse(
                description="storage_unavailable: file storage is unavailable."
            ),
        },
    )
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
        storage = selected_s3()
        if storage is not None:
            try:
                attached.storage_sha256 = upload_digest(upload)
            except ValueError:
                raise serializers.ValidationError(
                    {"file": ["Incomplete document upload."]}
                ) from None
            try:
                publication = attach_remote(
                    attached,
                    upload,
                    storage,
                    self.locked_document,
                    dispatch_after_commit,
                )
            except IntegrityError:
                return self.file_conflict()
            except OSError:
                return self.storage_unavailable()
        else:
            publication = self.attach_local(attached, upload)
            if isinstance(publication, Response):
                return publication
        return Response(
            DocumentFileSerializer(attached).data,
            status=201,
            headers={PUBLICATION_HEADER: publication.status},
        )

    def attach_local(self, attached, upload):
        document = attached.document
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
        except OSError as error:
            emit(
                "storage.failure",
                component="documents",
                outcome="failure",
                level="ERROR",
                logger=logger,
                legacy_message="Document file storage write failed",
                legacy_extra={
                    "document_id": document.pk,
                    "storage_key": attempted_name,
                },
                legacy_exc_info=True,
                document_id=document.pk,
                institution_id=document.institution_id,
                error_code="storage_unavailable",
                **exception_fields(error),
            )
            delete_blob(storage, attempted_name, document_id=document.pk)
            return self.storage_unavailable()
        # Assign the returned key as an already stored file, avoiding a second
        # physical write when inserting the model. It may differ after a collision.
        attached.file = stored_name
        try:
            with transaction.atomic():
                locked = self.locked_document(document)
                if (
                    locked.status != Document.Status.PENDING
                    or DocumentFile.objects.filter(document=locked).exists()
                ):
                    raise IntegrityError("File lifecycle conflict")
                attached.save(force_insert=True)
                publication = dispatch_after_commit(
                    document.pk, attached.pk, locked.processing_generation
                )
        except Exception as error:
            delete_blob(storage, stored_name, document_id=document.pk)
            if isinstance(error, IntegrityError):
                return self.file_conflict()
            raise
        return publication

    @extend_schema(request=None, responses={204: None, **FILE_ERRORS})
    @file.mapping.delete
    def delete_file(self, request, pk=None):
        document = self.get_object()
        with transaction.atomic():
            document = self.locked_document(document)
            if document.status != Document.Status.PENDING:
                return self.file_conflict()
            attached = getattr(document, "file", None)
            if attached is None:
                return self.no_file()
            attached.delete()
            Document.objects.filter(pk=document.pk).update(**CLEAR_RECOVERY)
        return Response(status=204)

    @staticmethod
    def no_file():
        return Response(
            {"detail": "Document has no attached file.", "code": "file_not_found"},
            status=404,
        )

    @staticmethod
    def storage_unavailable():
        return Response(
            {"detail": "File storage is unavailable.", "code": "storage_unavailable"},
            status=503,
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
