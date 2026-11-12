"""Public UUIDv4 boundary; internal services continue to receive integer PKs."""

import re
from uuid import UUID

from rest_framework.exceptions import NotFound

UUID4_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"


def public_uuid(value):
    # Canonical lower-case, hyphenated representation only. UUID() alone also
    # accepts integers, hex, braces and URNs, outside the public contract.
    if not isinstance(value, (str, UUID)) or not re.fullmatch(
        UUID4_PATTERN, str(value)
    ):
        raise NotFound()
    return UUID(str(value))


class PublicConversationLookupMixin:
    lookup_field = "public_id"
    lookup_url_kwarg = "pk"
    public_message_ids = True

    def get_object(self):
        value = public_uuid(self.kwargs[self.lookup_url_kwarg])
        queryset = self.filter_queryset(self.get_queryset())
        # Resolve only inside the original channel's authorized queryset.
        obj = queryset.filter(public_id=value).first()
        if obj is None:
            raise NotFound()
        self.check_object_permissions(self.request, obj)
        return obj
