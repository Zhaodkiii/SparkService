"""Compatibility for SparkClient's pre-bundle-header email deactivation flow."""
from accounts.models import AccountDeviceSession, SocialIdentity
from accounts.services.identity_scope_service import IdentityScopeService


def _sessions(email, device_id):
    return AccountDeviceSession.objects.filter(
        bundle_id=IdentityScopeService.HEALTH, device_id=device_id,
        status=AccountDeviceSession.Status.ACTIVE,
        trusted_device__is_revoked=False, trusted_device__device_id=device_id,
        trusted_device__bundle_id=IdentityScopeService.HEALTH,
        user__is_active=True, user__email__iexact=email,
        user__social_identities__bundle_id=IdentityScopeService.HEALTH,
        user__social_identities__provider=SocialIdentity.Provider.EMAIL,
        user__social_identities__provider_uid__iexact=email,
    ).exclude(refresh_jti="")


def _binding(query):
    # Re-login on the same installation reuses the session PK but increments
    # session_version. An ordinary JWT refresh keeps the login generation.
    rows = list(query.values_list(
        "id", "session_version", "user_id", "user__social_identities__id",
    )[:2])
    return ":".join(map(str, rows[0])) if len(rows) == 1 else ""


def capture_binding(request, data):
    # Missing headers describe the old protocol. They never establish identity.
    if ("X-Bundle-ID" in request.headers or "Authorization" in request.headers
            or request.user.is_authenticated or data["bundle_id"] != IdentityScopeService.HEALTH
            or request.data.get("scene") != "login" or data.get("provider_uid")):
        return ""
    return _binding(_sessions(data["email"], data["device_id"]))


def matches_binding(*, otp, user, claims):
    if (not claims or not otp.legacy_session_binding or otp.scene != "login"
            or claims.get("bundle_id") != IdentityScopeService.HEALTH
            or claims.get("device_id") != otp.device_id or not otp.device_id
            or not claims.get("device_session_id") or not claims.get("session_version")):
        return False
    sessions = _sessions(otp.email, otp.device_id).select_for_update().filter(
        pk=claims["device_session_id"], session_version=claims["session_version"],
        user=user, trusted_device__user=user, created_at__lt=otp.created_at,
    )
    return _binding(sessions) == otp.legacy_session_binding
