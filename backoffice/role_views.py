from backoffice.query import pagination, created_between
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView

from backoffice.audit import write_audit_log
from backoffice.models import (
    AdminAuditLog,
    AdminPermission,
    AdminRole,
    AdminRolePermission,
    AdminUserRole,
)
from backoffice.scope import (
    PlatformPermission,
)
from backoffice.serializers import (
    AdminAuditLogSerializer,
    AdminPermissionSerializer,
    AdminRolePermissionAssignSerializer,
    AdminRoleSerializer,
    AdminUserRoleAssignSerializer,
)
from common.response import success_response

User = get_user_model()


class RoleAdministrationPermission(PlatformPermission):
    required_permission_code = "button:rbac:role:assign"


class AdminRoleListCreateView(APIView):
    permission_classes = [RoleAdministrationPermission]

    def get(self, request):
        rows = AdminRole.objects.all().order_by("name", "id")
        payload = AdminRoleSerializer(rows, many=True).data
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )

    def post(self, request):
        serializer = AdminRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        payload = serializer.data
        write_audit_log(
            request,
            action="admin.rbac.role.create",
            resource_type="role",
            resource_id=str(payload["id"]),
            status_code=201,
        )
        return success_response(
            payload, msg="created", code=0, status_code=status.HTTP_201_CREATED
        )


class AdminRoleDetailView(APIView):
    permission_classes = [RoleAdministrationPermission]

    @transaction.atomic
    def patch(self, request, role_id: int):
        row = get_object_or_404(AdminRole.objects.select_for_update(), pk=role_id)
        serializer = AdminRoleSerializer(row, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        payload = serializer.data
        write_audit_log(
            request,
            action="admin.rbac.role.update",
            resource_type="role",
            resource_id=str(row.id),
            status_code=200,
        )
        return success_response(
            payload, msg="updated", code=0, status_code=status.HTTP_200_OK
        )


class AdminPermissionListCreateView(APIView):
    permission_classes = [RoleAdministrationPermission]

    def get(self, request):
        rows = AdminPermission.objects.all().order_by("permission_type", "code", "id")
        payload = AdminPermissionSerializer(rows, many=True).data
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )

    def post(self, request):
        serializer = AdminPermissionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        payload = serializer.data
        write_audit_log(
            request,
            action="admin.rbac.permission.create",
            resource_type="permission",
            resource_id=str(payload["id"]),
            status_code=201,
        )
        return success_response(
            payload, msg="created", code=0, status_code=status.HTTP_201_CREATED
        )


class AdminRolePermissionAssignView(APIView):
    permission_classes = [RoleAdministrationPermission]

    def get(self, request, role_id: int):
        role = get_object_or_404(AdminRole, pk=role_id)
        codes = list(
            AdminRolePermission.objects.filter(role=role)
            .select_related("permission")
            .values_list("permission__code", flat=True)
        )
        return success_response(
            {"role_id": role.id, "permission_codes": codes},
            msg="success",
            code=0,
            status_code=status.HTTP_200_OK,
        )

    @transaction.atomic
    def post(self, request, role_id: int):
        role = get_object_or_404(AdminRole.objects.select_for_update(), pk=role_id)
        serializer = AdminRolePermissionAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        codes = serializer.validated_data["permission_codes"]
        expected = serializer.validated_data["expected_permission_codes"]
        links = AdminRolePermission.objects.filter(role=role)
        current = set(links.values_list("permission__code", flat=True))
        if current != set(expected):
            raise ValidationError(
                {"expected_permission_codes": "其他管理员已修改授权，请刷新后重试"}
            )
        rows = list(
            AdminPermission.objects.select_for_update()
            .filter(code__in=codes)
            .order_by("pk")
        )
        mapping = {row.code: row for row in rows}

        if any(not row.is_active and row.code not in current for row in rows) or set(
            codes
        ) != set(mapping):
            raise ValidationError({"permission_codes": "权限已变更，请刷新后重新选择"})
        codes = sorted(mapping)
        removed = current - set(mapping)
        if removed:
            links.filter(permission__code__in=removed).delete()
        AdminRolePermission.objects.bulk_create(
            [
                AdminRolePermission(role=role, permission=mapping[code])
                for code in codes
                if code not in current
            ]
        )

        payload = {"role_id": role.id, "permission_codes": codes}
        write_audit_log(
            request,
            action="admin.rbac.role.permission.assign",
            resource_type="role",
            resource_id=str(role.id),
            response_payload=payload,
        )
        return success_response(
            payload, msg="updated", code=0, status_code=status.HTTP_200_OK
        )


class AdminUserRoleAssignView(APIView):
    permission_classes = [RoleAdministrationPermission]
    required_permission_code = "button:rbac:role:assign"

    def get(self, request, user_id: int):
        target = get_object_or_404(User, pk=user_id, is_staff=True)
        codes = list(
            AdminUserRole.objects.filter(user=target).values_list(
                "role__code", flat=True
            )
        )
        return success_response(
            {"user_id": target.pk, "username": target.username, "role_codes": codes}
        )

    @transaction.atomic
    def post(self, request, user_id: int):
        target = get_object_or_404(
            User.objects.select_for_update(), pk=user_id, is_staff=True
        )
        serializer = AdminUserRoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        role_codes = serializer.validated_data["role_codes"]
        expected = serializer.validated_data["expected_role_codes"]
        links = AdminUserRole.objects.filter(user=target)
        current = set(links.values_list("role__code", flat=True))
        if current != set(expected):
            raise ValidationError(
                {"expected_role_codes": "其他管理员已修改授权，请刷新后重试"}
            )
        rows = list(
            AdminRole.objects.select_for_update()
            .filter(code__in=role_codes)
            .order_by("pk")
        )
        mapping = {row.code: row for row in rows}

        if any(not row.is_active and row.code not in current for row in rows) or set(
            role_codes
        ) != set(mapping):
            raise ValidationError({"role_codes": "角色已变更，请刷新后重新选择"})
        role_codes = sorted(mapping)
        removed = current - set(mapping)
        if removed:
            links.filter(role__code__in=removed).delete()
        AdminUserRole.objects.bulk_create(
            [
                AdminUserRole(user=target, role=mapping[code])
                for code in role_codes
                if code not in current
            ]
        )

        payload = {"user_id": target.id, "role_codes": role_codes}
        write_audit_log(
            request,
            action="admin.rbac.user.role.assign",
            resource_type="user",
            resource_id=str(target.id),
            status_code=200,
            response_payload=payload,
        )
        return success_response(
            payload, msg="updated", code=0, status_code=status.HTTP_200_OK
        )


class AdminAuditLogListView(APIView):
    permission_classes = [PlatformPermission]
    required_permission_code = "audit:operator:list"

    def get(self, request):
        queryset = (
            AdminAuditLog.objects.select_related("user")
            .all()
            .order_by("-created_at", "-id")
        )
        action = (request.query_params.get("action") or "").strip()
        if action:
            queryset = queryset.filter(action__icontains=action)

        resource_type = (request.query_params.get("resource_type") or "").strip()
        if resource_type:
            queryset = queryset.filter(resource_type__icontains=resource_type)

        request_id = (request.query_params.get("request_id") or "").strip()
        if request_id:
            queryset = queryset.filter(request_id=request_id)

        path = (request.query_params.get("path") or "").strip()
        if path:
            queryset = queryset.filter(path__icontains=path)

        user_id = (request.query_params.get("user_id") or "").strip()
        if user_id.isascii() and user_id.isdigit() and len(user_id) <= 18:
            queryset = queryset.filter(user_id=int(user_id))

        status_code = (request.query_params.get("status_code") or "").strip()
        if status_code.isascii() and status_code.isdigit() and len(status_code) <= 18:
            queryset = queryset.filter(status_code=int(status_code))

        queryset = created_between(queryset, request)

        page, page_size = pagination(request)

        paginator = Paginator(queryset, page_size)
        page_obj = paginator.get_page(page)

        payload = {
            "items": AdminAuditLogSerializer(page_obj.object_list, many=True).data,
            "pagination": {
                "page": page_obj.number,
                "page_size": page_size,
                "total": paginator.count,
                "total_pages": paginator.num_pages,
            },
        }
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )
