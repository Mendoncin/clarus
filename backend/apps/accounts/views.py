from django.contrib.auth import logout
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .permissions import HasActiveInstitution
from .serializers import CurrentUserSerializer, LoginSerializer


class TokenView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        request=LoginSerializer,
        responses={
            200: inline_serializer("Token", {"token": serializers.CharField()}),
            400: OpenApiResponse(
                description="Invalid credentials or field validation errors."
            ),
            429: OpenApiResponse(
                description="Client IP rate limit exceeded; Retry-After when available."
            ),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        token, _ = Token.objects.get_or_create(user=serializer.validated_data["user"])
        return Response({"token": token.key})


class LogoutView(APIView):
    @extend_schema(
        request=None,
        responses={
            204: None,
            401: OpenApiResponse(
                description="Valid Token or browser session authentication required."
            ),
            429: OpenApiResponse(description="User rate limit exceeded."),
        },
    )
    def post(self, request):
        if request.auth is not None:
            request.auth.delete()
        else:
            logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(APIView):
    permission_classes = [IsAuthenticated, HasActiveInstitution]

    @extend_schema(
        responses={
            200: CurrentUserSerializer,
            401: OpenApiResponse(
                description="Valid Token or browser session authentication required."
            ),
            403: OpenApiResponse(description="Active Institution required."),
            429: OpenApiResponse(description="User rate limit exceeded."),
        }
    )
    def get(self, request):
        return Response(CurrentUserSerializer(request.user).data)
