"""Protect every invocation of the platform Admin login, retaining Django CSRF."""

import hashlib
import math

from django.contrib.admin import AdminSite
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UsernameField
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework.throttling import SimpleRateThrottle


class AdminLoginIPThrottle(SimpleRateThrottle):
    scope = "admin_login_ip"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class AdminLoginAccountThrottle(SimpleRateThrottle):
    scope = "admin_login_account"

    def get_cache_key(self, request, view):
        model = get_user_model()
        maximum = model._meta.get_field(model.USERNAME_FIELD).max_length
        # Match AuthenticationForm's NFKC/whitespace handling, including its
        # length guard against expensive normalization of invalid giant input.
        account = (
            UsernameField(max_length=maximum)
            .to_python(request.POST.get("username", ""))
            .lower()
        )
        if not account:
            return None
        digest = hashlib.sha256(account.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": digest}


class SecurityAdminSite(AdminSite):
    @method_decorator(sensitive_post_parameters())
    @method_decorator(never_cache)
    @method_decorator(csrf_protect)
    def login(self, request, extra_context=None):
        if request.method == "POST":
            buckets = [AdminLoginIPThrottle(), AdminLoginAccountThrottle()]
            denied = [
                bucket for bucket in buckets if not bucket.allow_request(request, self)
            ]
            if denied:
                from config.observability.throttling import annotate_denial

                for bucket in denied:
                    annotate_denial(request, bucket.scope)
                wait = max(bucket.wait() or 1 for bucket in denied)
                return HttpResponse(
                    "Too many login attempts. Try again later.",
                    status=429,
                    headers={"Retry-After": str(math.ceil(wait))},
                )
        return super().login(request, extra_context)
