from rest_framework.permissions import BasePermission
from django.conf import settings
from django.utils.module_loading import import_string


def has_permission_code(user_id, code):
    return import_string(settings.ADMIN_PERMISSION_CHECK)(user_id, code)


def has_business_permission(user, code):
    """Bridge explicit staff grants only in business views, never Django admin."""
    if not user or not user.is_active or not code:
        return False
    return user.has_perm(code) or (user.is_staff and has_permission_code(user.pk, code))


class AdminOnlyPermission(BasePermission):
    """
    Minimal RBAC guard: staff or superuser only.
    """

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active and (user.is_staff or user.is_superuser)
        )


class SuperAdminOnlyPermission(BasePermission):
    """Only Django superuser may access (system administrator)."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.is_superuser)


class AdminCodePermission(AdminOnlyPermission):
    """
    Fine-grained RBAC on top of staff/superuser gate.
    View should define `required_permission_code`.
    """

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if getattr(request.user, "is_superuser", False):
            return True
        required_code = getattr(view, "required_permission_code", "") or ""
        return has_permission_code(request.user.id, required_code)


def scope_for_request(request, action=None):
    return import_string(settings.ADMIN_SCOPE_RESOLVER)(request, action)


class PresetAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_active and
                    (request.user.is_superuser or has_business_permission(request.user, 'diary_presets.change_template')))
