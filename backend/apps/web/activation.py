"""First access only; standard token-scrubbing flow with serialized redemption."""

from functools import wraps

from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import (
    INTERNAL_RESET_SESSION_TOKEN,
    PasswordResetConfirmView,
)
from django.db import transaction
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.utils.translation import override
from django.views.decorators.cache import never_cache
from django.views.decorators.csp import csp_override
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters

from apps.accounts.invitations import invitation_tokens
from apps.accounts.models import User

from .views import WEB_CSP


def activation_headers(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        response = view(*args, **kwargs)
        response["Cache-Control"] = "no-store, max-age=0, private"
        response["Referrer-Policy"] = "no-referrer"
        return response

    return wrapped


@method_decorator(activation_headers, name="dispatch")
@method_decorator(never_cache, name="dispatch")
@method_decorator(sensitive_post_parameters(), name="dispatch")
@method_decorator(csp_override(WEB_CSP), name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class InvitationActivationView(PasswordResetConfirmView):
    template_name = "web/set_password.html"
    token_generator = invitation_tokens
    success_url = reverse_lazy("web:login")
    reset_url_token = "definir-senha"
    post_reset_login = False
    http_method_names = ["get", "post", "head", "options"]

    def dispatch(self, request, *args, **kwargs):
        with override("pt-br"):
            response = super().dispatch(request, *args, **kwargs)
            # Django initially puts the raw URL token in the in-memory session.
            # Replace it before SessionMiddleware persists anything to the DB.
            stored = request.session.get(INTERNAL_RESET_SESSION_TOKEN)
            if (
                isinstance(stored, str)
                and self.user
                and self.token_generator.check_token(self.user, stored)
            ):
                request.session[INTERNAL_RESET_SESSION_TOKEN] = (
                    self.token_generator.session_proof(stored)
                )
            if hasattr(response, "render"):
                response.render()
        response["Cache-Control"] = "no-store, max-age=0, private"
        response["Referrer-Policy"] = "no-referrer"
        return response

    def get_user(self, uidb64):
        # Bound untrusted numeric identifiers before Django's lookup/DB adapter.
        if len(uidb64) > 30:
            return None
        return super().get_user(uidb64)

    def form_invalid(self, form):
        if self.request.headers.get("Accept") == "application/json":
            return JsonResponse({"errors": form.errors}, status=400)
        return super().form_invalid(form)

    def form_valid(self, form):
        with transaction.atomic():
            # Role/deactivation writers lock Institution before User; activation
            # locks only User and never locks Institution, avoiding reverse order.
            user = (
                User.objects.select_for_update(of=("self",))
                .select_related("institution")
                .get(pk=self.user.pk)
            )
            token = self.request.session.get(INTERNAL_RESET_SESSION_TOKEN)
            if not self.token_generator.check_token(user, token):
                self.validlink = False
                if self.request.headers.get("Accept") == "application/json":
                    return JsonResponse({"code": "invitation_invalid"}, status=400)
                return self.render_to_response(self.get_context_data(), status=400)
            locked_form = SetPasswordForm(user, self.request.POST)
            if not locked_form.is_valid():
                return self.form_invalid(locked_form)
            locked_form.save()
        self.request.session.pop(INTERNAL_RESET_SESSION_TOKEN, None)
        if self.request.headers.get("Accept") == "application/json":
            return JsonResponse({"activated": True})
        return HttpResponseRedirect(self.get_success_url())
