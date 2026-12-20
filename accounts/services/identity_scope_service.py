"""Resolve client bundle_id into the shared account identity scope."""

from django.conf import settings


class IdentityScopeService:
    """
    Map a real client bundle_id to the SocialIdentity storage scope.

    SocialIdentity.bundle_id stores identity_scope (may be shared across Apps),
    while OTP / LoginAudit / TrustedDevice / AccountDeviceSession keep the real
    client bundle_id.
    """

    @staticmethod
    def resolve(bundle_id: str) -> str:
        normalized = (bundle_id or "").strip()
        if not normalized:
            return ""
        aliases = getattr(settings, "ACCOUNT_IDENTITY_SCOPE_ALIASES", None) or {}
        return aliases.get(normalized, normalized)

    HEALTH = "cn.Zhaodk.Health"
    TRAVEL = "cn.zhaodk.TravelDiary"

    @classmethod
    def is_travel(cls, bundle_id: str) -> bool:
        return cls.resolve(bundle_id) == cls.TRAVEL

    @classmethod
    def scope_for_user(cls, user) -> str:
        """Never infer ownership from the device that happened to log in last."""
        from common.exceptions import APIError

        scopes = {cls.resolve(value) for value in user.social_identities.values_list("bundle_id", flat=True)}
        if len(scopes) > 1 or "" in scopes:
            raise APIError("identity_scope_conflict", code=40381, status_code=403)
        # Completed deactivations no longer have a login identity. Preserve
        # their original domain without recreating a sign-in credential.
        if not scopes and not user.is_active and cls.imported_travel_users().filter(target_pk=str(user.pk)).exists():
            return cls.TRAVEL
        return next(iter(scopes), cls.HEALTH)

    @classmethod
    def imported_travel_users(cls):
        from accounts.models import TravelImportMap

        return TravelImportMap.objects.filter(model_label="auth.user", identity_scope=cls.TRAVEL)

    @classmethod
    def imported_travel_match(cls):
        from django.db.models import BigIntegerField, Exists, OuterRef
        from django.db.models.functions import Cast

        return Exists(cls.imported_travel_users().annotate(
            mapped_id=Cast("target_pk", BigIntegerField())
        ).filter(mapped_id=OuterRef("pk")))

    @classmethod
    def scoped_users(cls, bundle_id: str):
        from django.contrib.auth import get_user_model
        from django.db.models import Q

        scope = cls.resolve(bundle_id)
        allowed = Q(social_identities__bundle_id=scope)
        if scope == cls.HEALTH:
            allowed |= Q(social_identities__isnull=True) & (Q(is_active=True) | ~cls.imported_travel_match())
        elif scope == cls.TRAVEL:
            allowed |= Q(social_identities__isnull=True, is_active=False) & cls.imported_travel_match()
        return get_user_model().objects.filter(allowed).distinct()

    @classmethod
    def bundles_for(cls, scope):
        aliases = getattr(settings, "ACCOUNT_IDENTITY_SCOPE_ALIASES", {}) or {}
        return {scope, *(k for k, v in aliases.items() if v == scope)}
