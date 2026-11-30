import math

from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView, LogoutView
from django.http import HttpResponseForbidden
from django.shortcuts import render
from django.utils.csp import CSP
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_safe
from rest_framework.request import Request
from rest_framework.throttling import ScopedRateThrottle

WEB_CSP = {
    "default-src": [CSP.NONE],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "img-src": [CSP.SELF],
    "base-uri": [CSP.NONE],
    "object-src": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
    "form-action": [CSP.SELF],
}


class BrowserAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="E-mail",
        error_messages={
            "required": "Informe seu e-mail.",
            "invalid": "Informe um e-mail válido.",
        },
        widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True}),
    )
    password = forms.CharField(
        label="Senha",
        strip=False,
        error_messages={"required": "Informe sua senha."},
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    error_messages = {
        "invalid_login": "E-mail ou senha inválidos.",
        "inactive": "E-mail ou senha inválidos.",
    }


@method_decorator(csp_override(WEB_CSP), name="dispatch")
class BrowserLoginView(LoginView):
    template_name = "web/login.html"
    authentication_form = BrowserAuthenticationForm
    redirect_authenticated_user = True
    throttle_scope = "auth"

    def get_redirect_url(self, request=None):
        target = super().get_redirect_url(request)
        # Browser return destinations must be relative paths, never origins or login loops.
        if (
            target.startswith("/")
            and not target.startswith("//")
            and target.split("?", 1)[0] not in ("/login/", "/logout/")
        ):
            return target
        return ""

    def post(self, request, *args, **kwargs):
        throttle = ScopedRateThrottle()
        # Login is always IP scoped, including an existing session. No authentication runs here.
        if not throttle.allow_request(Request(request), self):
            from config.observability.throttling import annotate_denial

            annotate_denial(request, self.throttle_scope)
            wait = math.ceil(throttle.wait() or 0)
            response = self.render_to_response(
                self.get_context_data(
                    form=self.get_form_class()(), rate_limited=True, retry_after=wait
                ),
                status=429,
            )
            if wait:
                response["Retry-After"] = str(wait)
            return response
        return super().post(request, *args, **kwargs)


@method_decorator(csp_override(WEB_CSP), name="dispatch")
class BrowserLogoutView(LogoutView):
    next_page = "web:login"

    def get_redirect_url(self, request=None):
        return ""  # Logout always goes to the fixed login route.


@csp_override(WEB_CSP)
@never_cache
@login_required
@require_safe
def chat(request):
    return render(
        request, "web/chat.html", {"show_panel": institutional_admin(request.user)}
    )


def institutional_admin(user):
    return bool(
        user.is_authenticated
        and user.is_active
        and user.institution_id
        and user.institution.is_active
        and user.role == "admin"
        and not user.is_staff
        and not user.is_superuser
    )


@csp_override(WEB_CSP)
@never_cache
@login_required
@require_safe
def panel(request):
    if not institutional_admin(request.user):
        return HttpResponseForbidden(
            "Acesso restrito à administração da instituição.",
            content_type="text/plain; charset=utf-8",
        )
    from config.observability.events import bind_http_institution

    bind_http_institution(request.user.institution_id)
    return render(request, "web/panel.html")
