"""Compose account authentication and administrative product policy."""

from rest_framework.exceptions import PermissionDenied
from accounts.auth.authentication import SparkJWTAuthentication
from accounts.services.identity_scope_service import IdentityScopeService as Scope
from common.app_scope import allowed_bundles
from .products import ADMIN_SHARED, ADMIN_TRAVEL, TRAVEL, SHARED


def check_product(path, user, claims, declared=""):
    from backoffice.scope import can_manage_travel, can_manage_health

    bundle = claims.get("bundle_id") or ""
    if claims.get("session_class") == "web" or claims.get("web_session_id"):
        bundle = "cn.Zhaodk.Health.web"
    if (bundle and bundle not in allowed_bundles()) or (
        declared and bundle and declared != bundle
    ):
        raise PermissionDenied("bundle_id_mismatch")
    admin = path.startswith("/api/admin/v1/")
    prefix = "/api/admin/v1/" if admin else "/api/v1/"
    area = path.removeprefix(prefix).split("/", 1)[0]
    if admin or "/manage/" in path or path == "/api/v1/materials/available/":
        if admin and area in ADMIN_SHARED:
            return  # Scoped by the shared administration view.
        check = (
            can_manage_travel
            if area in (ADMIN_TRAVEL if admin else TRAVEL)
            else can_manage_health
        )
        if not check(user):
            raise PermissionDenied("admin_scope_denied")
        return
    if not path.startswith("/api/v1/"):
        return
    scope = Scope.scope_for_user(user)
    if (bundle or declared) and Scope.resolve(bundle or declared) != scope:
        raise PermissionDenied("account_scope_mismatch")
    travel = scope == Scope.TRAVEL
    if travel and (bundle != Scope.TRAVEL or not claims.get("device_session_id")):
        raise PermissionDenied("travel_session_required")
    if area not in SHARED and (area in TRAVEL) != travel:
        raise PermissionDenied("app_scope_denied")


class ScopedJWTAuthentication(SparkJWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result:
            user, token = result
            check_product(
                request.path_info, user, token, getattr(request, "client_bundle", "")
            )
        return result
