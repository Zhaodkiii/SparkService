from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.serializers import BooleanField, CharField, Serializer
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import (
    AccountDeactivation,
)
from backoffice.audit import write_audit_log
from backoffice.rbac import (
    get_user_menu_tree,
    get_user_role_codes,
)
from backoffice.scope import (
    HEALTH,
    TRAVEL,
    admin_users,
    allowed_scopes,
    platform_codes,
    scope_for_request,
)
from backoffice.serializers import (
    AdminUserSerializer,
)
from chat_sync.models import ChatMessage, ChatThread
from shared.permissions import AdminOnlyPermission
from common.response import error_response, success_response
from file_manager.models import ManagedFile
from medical.models import MedicalCase, Member

ADMIN_LOGIN_TOKEN_LIFETIME_DEFAULT = timedelta(days=1)
ADMIN_LOGIN_TOKEN_LIFETIME_REMEMBER = timedelta(days=30)
ADMIN_TOKEN_LIFETIME_CLAIM = "admin_token_lifetime_seconds"


class AdminAccessToken(AccessToken):
    lifetime = ADMIN_LOGIN_TOKEN_LIFETIME_DEFAULT

    def set_exp(
        self,
        claim: str = "exp",
        from_time=None,
        lifetime=None,
    ) -> None:
        if lifetime is None and ADMIN_TOKEN_LIFETIME_CLAIM in self.payload:
            lifetime = timedelta(seconds=int(self.payload[ADMIN_TOKEN_LIFETIME_CLAIM]))
        super().set_exp(claim=claim, from_time=from_time, lifetime=lifetime)


class AdminRefreshToken(RefreshToken):
    lifetime = ADMIN_LOGIN_TOKEN_LIFETIME_DEFAULT
    access_token_class = AdminAccessToken

    def set_exp(
        self,
        claim: str = "exp",
        from_time=None,
        lifetime=None,
    ) -> None:
        if lifetime is None and ADMIN_TOKEN_LIFETIME_CLAIM in self.payload:
            lifetime = timedelta(seconds=int(self.payload[ADMIN_TOKEN_LIFETIME_CLAIM]))
        super().set_exp(claim=claim, from_time=from_time, lifetime=lifetime)

    @property
    def access_token(self) -> AdminAccessToken:
        access = self.access_token_class()
        no_copy = self.no_copy_claims
        for claim, value in self.payload.items():
            if claim in no_copy:
                continue
            access[claim] = value
        access.set_exp(from_time=self.current_time)
        return access


def issue_admin_login_tokens(user, *, remember_me: bool = False) -> AdminRefreshToken:
    lifetime = (
        ADMIN_LOGIN_TOKEN_LIFETIME_REMEMBER
        if remember_me
        else ADMIN_LOGIN_TOKEN_LIFETIME_DEFAULT
    )
    refresh = AdminRefreshToken.for_user(user)
    refresh[ADMIN_TOKEN_LIFETIME_CLAIM] = int(lifetime.total_seconds())
    refresh.set_exp(from_time=refresh.current_time, lifetime=lifetime)
    return refresh


class AdminLoginSerializer(Serializer):
    username = CharField(max_length=150)
    password = CharField(max_length=128)
    remember_me = BooleanField(required=False, default=False)


class AdminAuthLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = AdminLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"]
        password = serializer.validated_data["password"]
        remember_me = serializer.validated_data.get("remember_me", False)

        user = authenticate(request=request, username=username, password=password)
        if user is None or not user.is_active:
            write_audit_log(
                request,
                action="admin.login.failed",
                resource_type="auth",
                status_code=401,
            )
            return error_response(
                msg="invalid_credentials",
                code=40101,
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if not (user.is_staff or user.is_superuser):
            write_audit_log(
                request,
                action="admin.login.denied",
                resource_type="auth",
                status_code=403,
            )
            return error_response(
                msg="not_admin_user", code=40301, status_code=status.HTTP_403_FORBIDDEN
            )

        token = issue_admin_login_tokens(user, remember_me=remember_me)
        payload = {
            "access": str(token.access_token),
            "refresh": str(token),
            "user": AdminUserSerializer(user).data,
        }
        write_audit_log(
            request,
            action="admin.login.success",
            resource_type="auth",
            resource_id=str(user.id),
            status_code=200,
        )
        return success_response(
            payload, msg="login_success", code=0, status_code=status.HTTP_200_OK
        )


class AdminAuthProfileView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request):
        role_codes = get_user_role_codes(request.user.id)
        from backoffice.rbac import effective_permission_codes

        permission_codes = sorted(effective_permission_codes(request.user))
        scopes = sorted(allowed_scopes(request.user))
        payload = {
            "user": AdminUserSerializer(request.user).data,
            "roles": role_codes,
            "identity_scopes": scopes,
            "products": [
                item for item in settings.ADMIN_PRODUCTS if item["scope"] in scopes
            ],
            "permissions": permission_codes,
            "platform_permissions": sorted(platform_codes(request.user)),
            "menus": get_user_menu_tree(request.user.id),
        }
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )


class AdminDashboardOverviewView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request):
        scopes = scope_for_request(request)
        users = admin_users(request)
        travel = {}
        if TRAVEL in scopes:
            from backoffice.rbac import effective_permission_codes
            from print_orders.models import Order
            from support_center.models import Ticket

            codes = effective_permission_codes(request.user)
            if request.user.is_superuser or "print_orders.change_order" in codes:
                travel["orders"] = Order.objects.count()
                travel["pending_refunds"] = Order.objects.filter(
                    refund_state__in=[
                        "pending",
                        "processing",
                        "unknown",
                        "blocked",
                        "exception",
                    ]
                ).count()
            if request.user.is_superuser or "support_center.view_all_tickets" in codes:
                travel["open_tickets"] = Ticket.objects.exclude(status="closed").count()
        payload = {
            "travel": travel,
            "users": {
                "total": users.count(),
                "active": users.filter(is_active=True).count(),
                "staff": users.filter(is_staff=True).count(),
            },
            "chat": {
                "threads": ChatThread.objects.filter(is_deleted=False).count()
                if HEALTH in scopes
                else 0,
                "messages": ChatMessage.objects.filter(tombstone=False).count()
                if HEALTH in scopes
                else 0,
            },
            "medical": {
                "members": Member.objects.filter(is_deleted=False).count()
                if HEALTH in scopes
                else 0,
                "cases": MedicalCase.objects.filter(is_deleted=False).count()
                if HEALTH in scopes
                else 0,
            },
            "files": {
                "managed": ManagedFile.objects.filter(
                    user__in=users, is_deleted=False
                ).count(),
                "public": ManagedFile.objects.filter(
                    user__in=users, is_deleted=False, is_public=True
                ).count(),
            },
            "deactivation": {
                "requested": AccountDeactivation.objects.filter(
                    user__in=users,
                    state=AccountDeactivation.DeactivationState.REQUESTED,
                ).count(),
                "failed": AccountDeactivation.objects.filter(
                    user__in=users, state=AccountDeactivation.DeactivationState.FAILED
                ).count(),
            },
        }
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )
