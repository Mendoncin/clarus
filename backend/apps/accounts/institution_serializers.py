"""Strict institutional account contracts; never expose platform authority."""

from rest_framework import serializers

from .models import User


class ExactFieldsSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        allowed = {name for name, field in self.fields.items() if not field.read_only}
        if not isinstance(data, dict) or set(data) - allowed:
            raise serializers.ValidationError(
                {"non_field_errors": ["Campos não permitidos na solicitação."]}
            )
        return super().to_internal_value(data)


class InstitutionUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "last_login",
            "date_joined",
        )
        read_only_fields = fields


class InstitutionUserCreateSerializer(ExactFieldsSerializer):
    email = serializers.EmailField(max_length=254)
    first_name = serializers.CharField(
        max_length=150, allow_blank=True, required=False, default=""
    )
    last_name = serializers.CharField(
        max_length=150, allow_blank=True, required=False, default=""
    )
    role = serializers.ChoiceField(choices=User.Role.choices, default=User.Role.MEMBER)

    def validate_email(self, value):
        return User.objects.normalize_email(value)


class InstitutionUserUpdateSerializer(ExactFieldsSerializer):
    first_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    last_name = serializers.CharField(max_length=150, allow_blank=True, required=False)
    role = serializers.ChoiceField(choices=User.Role.choices, required=False)
    is_active = serializers.BooleanField(required=False)


class InvitationResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["handed_off", "delivery_unconfirmed"])
    detail = serializers.CharField()


class InstitutionUserCreatedSerializer(serializers.Serializer):
    user = InstitutionUserSerializer()
    invitation = InvitationResultSerializer()
