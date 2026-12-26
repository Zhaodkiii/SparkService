from rest_framework_simplejwt.serializers import (
    TokenRefreshSerializer as SimpleJWTTokenRefreshSerializer,
)
from rest_framework_simplejwt.tokens import RefreshToken


class StaffSessionToken(RefreshToken):
    """Rotating a staff session never extends its original sign-in deadline."""

    def set_exp(self, claim="exp", from_time=None, lifetime=None):
        if claim == "exp" and self.payload.get("exp"):
            return
        super().set_exp(claim, from_time, lifetime)

    @property
    def access_token(self):
        token = super().access_token
        if self.get("admin_token_lifetime_seconds"):
            token["exp"] = self["exp"]
        else:
            token["exp"] = min(token["exp"], self["exp"])
        return token


class StaffTokenRefreshSerializer(SimpleJWTTokenRefreshSerializer):
    token_class = StaffSessionToken
