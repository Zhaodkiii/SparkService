"""Authorization for shared administration across the two account domains."""

from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework.permissions import BasePermission
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import TrustedDevice
from accounts.services.user_scope import users_for_scopes
from accounts.services.identity_scope_service import IdentityScopeService as Identity
from backoffice.models import AdminUserRole
from backoffice.rbac import get_user_permission_codes

HEALTH, TRAVEL = Identity.HEALTH, Identity.TRAVEL
from django.conf import settings

TRAVEL_PREFIXES = tuple(label + "." for label in settings.ADMIN_TRAVEL_LABELS) + (
    "menu:ai:production",
    "button:ai:production:",
    "menu:ai:runtime",
    "button:ai:runtime:",
    "menu:content:",
    "menu:invitations",
)


def product_scopes(codes):
    travel = "scope:travel" in codes or any(
        c.startswith(TRAVEL_PREFIXES) for c in codes
    )
    return ({TRAVEL} if travel else set()) | (
        {HEALTH} if "scope:health" in codes or not travel else set()
    )


def allowed_scopes(user):
    if not (
        user
        and user.is_authenticated
        and user.is_active
        and (user.is_staff or user.is_superuser)
    ):
        return set()
    if user.is_superuser:
        return {TRAVEL, HEALTH}
    codes = set(get_user_permission_codes(user.pk)) | user.get_all_permissions()
    return product_scopes(codes)


def can_manage_travel(user):
    return TRAVEL in allowed_scopes(user)


def can_manage_health(user):
    return HEALTH in allowed_scopes(user)


def scope_for_request(request, action=None):
    selected = (request.query_params.get("identity_scope") or "").strip()
    if selected and selected not in {HEALTH, TRAVEL}:
        raise ValidationError("未知账号作用域")
    allowed = allowed_scopes(request.user)
    if action and not request.user.is_superuser:
        # Evaluate the permission and domain together per role.
        granted = set()
        for codes in _role_grants(request.user):
            if action in codes:
                granted |= product_scopes(codes)
        allowed &= granted
    if selected:
        allowed &= {selected}
    if not allowed:
        raise PermissionDenied("无权管理该应用")
    return allowed


def scoped_users(user, queryset=None, scope=""):
    allowed = allowed_scopes(user)
    if scope:
        allowed &= {Identity.resolve(scope)}
    return users_for_scopes(
        queryset if queryset is not None else get_user_model().objects.all(), allowed
    )


def admin_users(request, action=None):
    return users_for_scopes(
        get_user_model().objects.all(), scope_for_request(request, action)
    )


def admin_devices(request, action=None):
    scopes = scope_for_request(request, action)
    if scopes == {HEALTH, TRAVEL}:
        return TrustedDevice.objects.all()
    bundles = Identity.bundles_for(next(iter(scopes)))
    owners = users_for_scopes(get_user_model().objects.all(), scopes)
    return TrustedDevice.objects.filter(
        Q(user__isnull=True) | Q(user__in=owners), bundle_id__in=bundles
    )


def _role_grants(user):
    rows = AdminUserRole.objects.filter(
        user=user,
        role__is_active=True,
        role__role_permissions__permission__is_active=True,
    ).values_list("role_id", "role__role_permissions__permission__code")
    grants = {}
    for role, code in rows:
        grants.setdefault(role, set()).add(code)
    return grants.values()


def platform_codes(user):
    """Only a single role spanning both products may grant platform actions."""
    if not (user.is_authenticated and user.is_active and user.is_staff):
        return set()
    return {
        code
        for codes in _role_grants(user)
        if product_scopes(codes) == {HEALTH, TRAVEL}
        for code in codes
    }


class PlatformPermission(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if user.is_active and user.is_superuser:
            return True
        required = getattr(
            view,
            "required_permission_code",
            getattr(self, "required_permission_code", ""),
        )
        return bool(required and required in platform_codes(user))
