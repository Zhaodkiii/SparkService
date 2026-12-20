"""Authorization for shared administration across the two account domains."""
from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q
from rest_framework.permissions import BasePermission
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import SocialIdentity, TrustedDevice
from accounts.services.identity_scope_service import IdentityScopeService as Identity
from backoffice.models import AdminUserRole
from backoffice.rbac import get_user_permission_codes

HEALTH, TRAVEL = Identity.HEALTH, Identity.TRAVEL
TRAVEL_LABELS = {
    "billing", "diary_presets", "material_library", "font_library",
    "print_orders", "public_experience", "support_center", "ai_production",
    "diary_customizations", "ai_runtime",
}
TRAVEL_PREFIXES = tuple(label + "." for label in TRAVEL_LABELS) + (
    "menu:ai:production", "button:ai:production:", "menu:ai:runtime",
    "button:ai:runtime:", "menu:content:", "menu:invitations",
)


def product_scopes(codes):
    travel = "scope:travel" in codes or any(c.startswith(TRAVEL_PREFIXES) for c in codes)
    return ({TRAVEL} if travel else set()) | (
        {HEALTH} if "scope:health" in codes or not travel else set()
    )


def allowed_scopes(user):
    if not (user and user.is_authenticated and user.is_active and (user.is_staff or user.is_superuser)):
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
        links = AdminUserRole.objects.filter(user=request.user, role__is_active=True)
        for link in links:
            codes = set(link.role.role_permissions.filter(
                permission__is_active=True).values_list("permission__code", flat=True))
            if action in codes:
                granted |= product_scopes(codes)
        allowed &= granted
    if selected:
        allowed &= {selected}
    if not allowed:
        raise PermissionDenied("无权管理该应用")
    return allowed


def users_for_scopes(queryset, scopes):
    if not scopes:
        return queryset.none()
    if scopes == {HEALTH, TRAVEL}:
        return queryset
    scope = next(iter(scopes))
    ids = SocialIdentity.objects.filter(user_id=OuterRef("pk"))
    accepted = Identity.bundles_for(scope)
    queryset = queryset.filter(~Exists(ids.exclude(bundle_id__in=accepted)))
    imported = Q(is_active=False) & Identity.imported_travel_match()
    if scope == TRAVEL:
        return queryset.filter(Exists(ids) | imported)
    return queryset.filter(~imported)


def scoped_users(user, queryset=None, scope=""):
    allowed = allowed_scopes(user)
    if scope:
        allowed &= {Identity.resolve(scope)}
    return users_for_scopes(queryset if queryset is not None else get_user_model().objects.all(), allowed)


def admin_users(request, action=None):
    return users_for_scopes(get_user_model().objects.all(), scope_for_request(request, action))


def admin_devices(request, action=None):
    scopes = scope_for_request(request, action)
    if scopes == {HEALTH, TRAVEL}:
        return TrustedDevice.objects.all()
    bundles = Identity.bundles_for(next(iter(scopes)))
    owners = users_for_scopes(get_user_model().objects.all(), scopes)
    return TrustedDevice.objects.filter(Q(user__isnull=True) | Q(user__in=owners), bundle_id__in=bundles)


class PlatformPermission(BasePermission):
    """Global logs and process controls cannot be projected into one product."""

    def has_permission(self, request, view):
        if not request.user.is_authenticated or not request.user.is_active:
            return False
        if request.user.is_superuser:
            return True
        if allowed_scopes(request.user) != {HEALTH, TRAVEL}:
            return False
        required = getattr(view, "required_permission_code", getattr(self, "required_permission_code", ""))
        if not required:
            return False
        # A single role must grant the action for both domains.
        for link in AdminUserRole.objects.filter(user=request.user, role__is_active=True):
            codes = set(link.role.role_permissions.filter(
                permission__is_active=True).values_list("permission__code", flat=True))
            if required in codes and product_scopes(codes) == {HEALTH, TRAVEL}:
                return True
        return False
