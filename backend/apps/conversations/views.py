from django.db.models import Prefetch
from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import HasActiveInstitution

from .models import Conversation, Message
from .serializers import ConversationDetailSerializer, ConversationSerializer


class ConversationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsAuthenticated, HasActiveInstitution]
    http_method_names = ["get", "head", "options"]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ConversationDetailSerializer
        return ConversationSerializer

    def get_queryset(self):
        queryset = (
            Conversation.objects.filter(
                institution_id=self.request.user.institution_id, user=self.request.user
            )
            .select_related("assistant")
            .order_by("-updated_at", "-id")
        )
        if self.action == "retrieve":
            queryset = queryset.prefetch_related(
                Prefetch("messages", queryset=Message.objects.order_by("id"))
            )
        return queryset
