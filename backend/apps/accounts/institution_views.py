"""Institutional users; separate from global operator provisioning in Django Admin."""

from config.observability.throttling import (
    ObservedScopedRateThrottle as ScopedRateThrottle,
)
from config.observability.throttling import ObservedUserRateThrottle as UserRateThrottle
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .institution_serializers import (
    ExactFieldsSerializer,
    InstitutionUserCreatedSerializer,
    InstitutionUserCreateSerializer,
    InstitutionUserSerializer,
    InstitutionUserUpdateSerializer,
    InvitationResultSerializer,
)
from .institution_services import (
    AdministrationConflict,
    create_institution_user,
    locked_administrator,
    update_institution_user,
)
from .invitations import eligible, send_invitation
from .models import User
from .permissions import HasActiveInstitution, IsInstitutionAdmin

ERRORS = {
    400: OpenApiResponse(
        description="Campos inválidos ou não permitidos; e-mail indisponível."
    ),
    401: OpenApiResponse(description="Autenticação Token ou sessão necessária."),
    403: OpenApiResponse(
        description="Administrador ativo de Instituição ativa necessário."
    ),
    404: OpenApiResponse(
        description="Recurso indisponível nesta Instituição ou página inexistente."
    ),
    409: OpenApiResponse(
        description="self_modification_forbidden, last_institution_admin ou invitation_ineligible; nenhuma alteração aplicada."
    ),
    429: OpenApiResponse(
        description="Limite por administrador excedido; Retry-After quando disponível."
    ),
}


@extend_schema_view(
    list=extend_schema(responses={200: InstitutionUserSerializer(many=True), **ERRORS}),
    retrieve=extend_schema(responses={200: InstitutionUserSerializer, **ERRORS}),
    create=extend_schema(
        request=InstitutionUserCreateSerializer,
        responses={201: InstitutionUserCreatedSerializer, **ERRORS},
        description="Cria conta com senha inutilizável e envia convite por e-mail. Role padrão: member. 201 confirma criação; invitation.status distingue entrega ao backend de falha não confirmada. Nunca retorna token/URL. Limite institution_user_creation por administrador.",
    ),
    partial_update=extend_schema(
        request=InstitutionUserUpdateSerializer,
        responses={200: InstitutionUserSerializer, **ERRORS},
        description="Serializa alterações com lock da Instituição e revalida o administrador. Preserva um admin ativo com senha utilizável; desativação revoga permanentemente sessões anteriores, Token e convites pendentes. Reativação exige novo login ou novo convite elegível.",
    ),
)
class InstitutionUserViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated, HasActiveInstitution, IsInstitutionAdmin]
    serializer_class = InstitutionUserSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get_throttles(self):
        throttles = [UserRateThrottle()]
        scopes = {
            "create": "institution_user_creation",
            "invite": "institution_invitation",
        }
        if self.action in scopes:
            self.throttle_scope = scopes[self.action]
            throttles.append(ScopedRateThrottle())
        return throttles

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return User.objects.none()
        return User.objects.filter(
            institution_id=self.request.user.institution_id
        ).order_by("id")

    def create(self, request, *args, **kwargs):
        serializer = InstitutionUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Creation also consumes the shared invitation quota before any write/send.
        self.throttle_scope = "institution_invitation"
        throttle = ScopedRateThrottle()
        if not throttle.allow_request(request, self):
            self.throttled(request, wait=throttle.wait())
        user = create_institution_user(
            institution_id=request.user.institution_id,
            actor_id=request.user.pk,
            data=serializer.validated_data,
        )
        return Response(
            {
                "user": InstitutionUserSerializer(user).data,
                "invitation": send_invitation(user),
            },
            status=201,
        )

    def partial_update(self, request, *args, **kwargs):
        # Resolve only through the scoped queryset before handing the ID to service.
        target = self.get_object()
        serializer = InstitutionUserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = update_institution_user(
            institution_id=request.user.institution_id,
            actor_id=request.user.pk,
            target_id=target.pk,
            data=serializer.validated_data,
        )
        return Response(InstitutionUserSerializer(user).data)

    @extend_schema(
        request=ExactFieldsSerializer,
        responses={200: InvitationResultSerializer, **ERRORS},
        description="Reenvia convite somente para conta ativa sem senha utilizável. Envia ao e-mail cadastrado, nunca retorna token/URL. Limite institution_invitation por administrador, compartilhado com criação. Links anteriores podem continuar válidos até ativação/expiração.",
    )
    @action(detail=True, methods=["post"], url_path="invite")
    def invite(self, request, pk=None):
        target = self.get_object()
        serializer = ExactFieldsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            locked_administrator(request.user.institution_id, request.user.pk)
            target = get_object_or_404(
                self.get_queryset().select_for_update(), pk=target.pk
            )
            if not eligible(target):
                raise AdministrationConflict(
                    "invitation_ineligible",
                    "Convite disponível apenas para conta ativa que ainda não definiu senha.",
                )
        return Response(send_invitation(target))
