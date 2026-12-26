
from backoffice.query import pagination
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import (
    Case,
    DateTimeField,
    Exists,
    F,
    IntegerField,
    Max,
    OuterRef,
    Prefetch,
    Q,
    TextField,
    Value,
    When,
)
from django.db.models.functions import Cast, Coalesce, Greatest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from accounts.deactivation.tasks import process_deactivation_task
from accounts.models import (
    AccountDeactivation,
    AccountDeactivationAudit,
    AccountDeviceSession,
    LoginAudit,
    SocialIdentity,
    TrustedDevice,
)
from accounts.services.phone_number_service import PhoneNumberService
from ai_config.services import TrialService
from backoffice.audit import write_audit_log
from backoffice.query_params import (
    InvalidAdminDatetimeParam,
    parse_admin_datetime_param,
)
from backoffice.scope import (
    HEALTH,
    TRAVEL,
    admin_devices,
    admin_users,
    scope_for_request,
    users_for_scopes,
)
from backoffice.serializers import (
    AdminDeactivationAuditSerializer,
    AdminDeactivationSerializer,
    AdminDeviceRevokeSerializer,
    AdminDeviceSerializer,
    AdminUserDeviceSessionSerializer,
    AdminUserListSerializer,
    AdminUserProGrantSerializer,
    AdminUserProRecycleSerializer,
    AdminUserSerializer,
    AdminUserSocialIdentitySerializer,
    AdminUserStatusSerializer,
    AdminUserTrustedDeviceSerializer,
)
from backoffice.sorting import resolve_admin_sort
from shared.permissions import AdminCodePermission, AdminOnlyPermission
from common.response import error_response, success_response
from notification_center.models import NotificationMessage
from notification_center.services import NotificationCenterService
from subscriptions.services.pro_entitlement_resolver import ProEntitlementResolver

User = get_user_model()

# MySQL GREATEST 遇 NULL 即返回 NULL；排序前 Coalesce 到哨兵值，并 Cast 为 char 避免驱动转换异常
_LAST_USED_SORT_EPOCH = Cast(Value("1970-01-01 00:00:00"), DateTimeField())


def _last_used_greatest_expr():
    return Greatest(
        Coalesce(F("_max_device_seen"), _LAST_USED_SORT_EPOCH),
        Coalesce(F("_max_session_refresh"), _LAST_USED_SORT_EPOCH),
        Coalesce(F("last_login"), _LAST_USED_SORT_EPOCH),
    )


def _has_last_used_case():
    return Case(
        When(
            Q(_max_device_seen__isnull=False)
            | Q(_max_session_refresh__isnull=False)
            | Q(last_login__isnull=False),
            then=Value(1),
        ),
        default=Value(0),
        output_field=IntegerField(),
    )


def _annotate_users_last_used(queryset, *, include_sort_text: bool = False):
    greatest = _last_used_greatest_expr()
    annotations = {
        "has_last_used": _has_last_used_case(),
        "last_used_sort_dt": greatest,
    }
    if include_sort_text:
        annotations["last_used_sort"] = Cast(greatest, TextField())
    return queryset.annotate(**annotations)


def _build_admin_user_search_filter(query: str) -> Q:
    q = (query or "").strip()
    if not q:
        return Q()
    filters = Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q)
    if q.isdigit():
        filters |= Q(id=int(q))
    phone_candidates: set[str] = {q}
    if q.isdigit() and len(q) >= 7:
        try:
            phone_candidates.add(PhoneNumberService.normalize_e164(q))
        except Exception:
            pass
        if not q.startswith("+"):
            try:
                phone_candidates.add(PhoneNumberService.normalize_e164(f"+{q}"))
            except Exception:
                pass
    elif q.startswith(("+", "00")):
        try:
            phone_candidates.add(PhoneNumberService.normalize_e164(q))
        except Exception:
            pass
    phone_user_ids = SocialIdentity.objects.filter(
        provider=SocialIdentity.Provider.PHONE,
        provider_uid__in=[value for value in phone_candidates if value],
    ).values_list("user_id", flat=True)
    if phone_user_ids:
        filters |= Q(id__in=phone_user_ids)
    return filters



class AdminUserListView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request):
        try:
            date_joined_after = parse_admin_datetime_param(request, "date_joined_after")
            date_joined_before = parse_admin_datetime_param(request, "date_joined_before")
            last_used_after = parse_admin_datetime_param(request, "last_used_after")
            last_used_before = parse_admin_datetime_param(request, "last_used_before")
        except InvalidAdminDatetimeParam as exc:
            return error_response(
                msg="invalid_datetime_param",
                code=40001,
                status_code=status.HTTP_400_BAD_REQUEST,
                data={"field": exc.field},
            )

        queryset = admin_users(request).select_related("trial_application").annotate(
            _travel_account=Exists(SocialIdentity.objects.filter(user_id=OuterRef("pk"), bundle_id=TRAVEL)),
            _max_device_seen=Max("trusted_devices__last_seen"),
            _max_session_refresh=Max("device_sessions__last_refreshed_at"),
        ).prefetch_related(
            Prefetch(
                "social_identities",
                queryset=SocialIdentity.objects.filter(provider=SocialIdentity.Provider.PHONE).order_by("-updated_at", "-id"),
                to_attr="_phone_identities",
            )
        )
        query = (request.query_params.get("q") or "").strip()
        if query:
            queryset = queryset.filter(_build_admin_user_search_filter(query))

        is_active = request.query_params.get("is_active")
        if is_active in {"true", "false"}:
            queryset = queryset.filter(is_active=(is_active == "true"))

        bundle_id = (request.query_params.get("bundle_id") or "").strip()
        if bundle_id:
            device_exists = TrustedDevice.objects.filter(user_id=OuterRef("pk"), bundle_id=bundle_id)
            session_exists = AccountDeviceSession.objects.filter(user_id=OuterRef("pk"), bundle_id=bundle_id)
            audit_exists = LoginAudit.objects.filter(user_id=OuterRef("pk"), bundle_id=bundle_id)
            queryset = queryset.annotate(
                _bundle_device_exists=Exists(device_exists),
                _bundle_session_exists=Exists(session_exists),
                _bundle_audit_exists=Exists(audit_exists),
            ).filter(
                Q(_bundle_device_exists=True) | Q(_bundle_session_exists=True) | Q(_bundle_audit_exists=True)
            )

        if date_joined_after:
            queryset = queryset.filter(date_joined__gte=date_joined_after)
        if date_joined_before:
            queryset = queryset.filter(date_joined__lte=date_joined_before)

        sort_by = (request.query_params.get("sort_by") or "").strip()
        order = (request.query_params.get("order") or "").strip().lower()
        need_last_used_filter = last_used_after is not None or last_used_before is not None
        need_last_used_sort = sort_by == "last_used_at" and order in {"asc", "desc"}
        if need_last_used_filter or need_last_used_sort:
            queryset = _annotate_users_last_used(queryset, include_sort_text=need_last_used_sort)

        if last_used_after:
            queryset = queryset.filter(has_last_used=1, last_used_sort_dt__gte=last_used_after)
        if last_used_before:
            queryset = queryset.filter(has_last_used=1, last_used_sort_dt__lte=last_used_before)

        order_by = resolve_admin_sort(
            request,
            allowed={
                "id": {
                    "asc": ["id"],
                    "desc": ["-id"],
                },
                "date_joined": {
                    "asc": ["date_joined", "id"],
                    "desc": ["-date_joined", "-id"],
                },
                "last_used_at": {
                    # has_last_used 优先，保证升序/降序时空值都排在最后（兼容 MySQL）
                    "asc": ["-has_last_used", "last_used_sort", "id"],
                    "desc": ["-has_last_used", "-last_used_sort", "-id"],
                },
            },
            default=("date_joined", "desc"),
        )
        queryset = queryset.order_by(*order_by)

        page, page_size = pagination(request)

        paginator = Paginator(queryset, page_size)
        page_obj = paginator.get_page(page)
        rows = AdminUserListSerializer(page_obj.object_list, many=True).data
        payload = {
            "items": rows,
            "pagination": {
                "page": page_obj.number,
                "page_size": page_size,
                "total": paginator.count,
                "total_pages": paginator.num_pages,
            },
        }
        return success_response(payload, msg="success", code=0, status_code=status.HTTP_200_OK)


class AdminUserStatusView(APIView):
    permission_classes = [AdminCodePermission]
    required_permission_code = "button:user:status:update"

    def post(self, request, user_id: int):
        target = get_object_or_404(admin_users(request, self.required_permission_code), pk=user_id)
        serializer = AdminUserStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if target.id == request.user.id and serializer.validated_data["is_active"] is False:
            return success_response(
                {"detail": "cannot_deactivate_self"},
                msg="invalid_operation",
                code=40001,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        target.is_active = serializer.validated_data["is_active"]
        target.save(update_fields=["is_active"])

        payload = AdminUserSerializer(target).data
        write_audit_log(
            request,
            action="admin.user.status.update",
            resource_type="user",
            resource_id=str(target.id),
            status_code=200,
            response_payload=payload,
        )
        return success_response(payload, msg="updated", code=0, status_code=status.HTTP_200_OK)


class AdminUserDetailView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request, user_id: int):
        user = get_object_or_404(admin_users(request).select_related("trial_application"), pk=user_id)
        trusted_devices = TrustedDevice.objects.filter(user=user).order_by("-last_seen", "-id")
        device_sessions = (
            AccountDeviceSession.objects.filter(user=user)
            .select_related("trusted_device")
            .order_by("-updated_at", "-id")
        )
        auth_identities = SocialIdentity.objects.filter(user=user).order_by("provider", "-updated_at", "-id")
        is_travel = auth_identities.filter(bundle_id=TRAVEL).exists()
        if is_travel:
            pro = {"is_pro": False, "status": "none", "expires_at": None, "trial_id": None}
        else:
            pro = TrialService.build_pro_summary(user=user)
            pro["is_pro"] = ProEntitlementResolver.is_pro_user(user=user)
        user_data = AdminUserSerializer(user).data
        user_data["identity_scope"] = TRAVEL if is_travel else HEALTH
        user_data["is_pro"] = pro["is_pro"]
        user_data["pro_status"] = pro["status"]
        user_data["pro_expires_at"] = pro["expires_at"]
        payload = {
            "user": user_data,
            "pro": pro,
            "auth_identities": AdminUserSocialIdentitySerializer(auth_identities, many=True).data,
            "trusted_devices": AdminUserTrustedDeviceSerializer(trusted_devices, many=True).data,
            "device_sessions": AdminUserDeviceSessionSerializer(device_sessions, many=True).data,
        }
        return success_response(payload, msg="success", code=0, status_code=status.HTTP_200_OK)


def _send_membership_pro_notification(
    *,
    request,
    user_id: int,
    business_scene: str,
    title: str,
    body: str,
    business_id: str,
    channels: list[str],
    status_value: str,
    application_id=None,
):
    try:
        NotificationCenterService.send_to_user_sync(
            campaign_id=None,
            user_id=user_id,
            channels=channels,
            title=title,
            body=body,
            payload={
                "type": "ai_trial_application_result",
                "status": status_value,
                "application_id": application_id,
                "refresh_ai_config": True,
                "route": "ai_settings",
            },
            created_by_id=getattr(request.user, "id", None),
            request_id=getattr(request, "request_id", "") or "",
            business_scene=business_scene,
            business_reference_type="trial_application",
            business_id=business_id,
            idempotency_key=f"{business_scene}:{business_id}:manual",
            source="backoffice.user_pro",
            actor_type="admin",
            actor_id=str(getattr(request.user, "id", "") or ""),
        )
    except Exception:
        # 通知失败不影响 Pro 操作结果
        pass


class AdminUserProGrantView(APIView):
    permission_classes = [AdminCodePermission]
    required_permission_code = "button:user:pro:grant"

    @transaction.atomic
    def post(self, request, user_id: int):
        scope = scope_for_request(request, self.required_permission_code) & {HEALTH}
        target = get_object_or_404(users_for_scopes(User.objects.all(), scope), pk=user_id)
        serializer = AdminUserProGrantSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        note = serializer.validated_data.get("note", "")
        try:
            trial, grant_req, previous_status = TrialService.admin_grant_user_trial(
                user=target,
                grant_days=serializer.validated_data.get("grant_days"),
                expires_at=serializer.validated_data.get("expires_at"),
                note=note,
            )
        except ValueError as exc:
            return error_response(msg=str(exc), code=40001, status_code=status.HTTP_400_BAD_REQUEST)

        _send_membership_pro_notification(
            request=request,
            user_id=target.id,
            business_scene="membership.pro_trial.manually_granted",
            title="已发放 Pro 试用权限",
            body="系统已为你发放 Pro 模型试用权限。",
            business_id=str(grant_req.id),
            channels=[
                NotificationMessage.Channel.APNS,
                NotificationMessage.Channel.EMAIL,
                NotificationMessage.Channel.SMS,
            ],
            status_value="active",
            application_id=grant_req.id,
        )

        pro = TrialService.build_pro_summary(user=target)
        pro["is_pro"] = ProEntitlementResolver.is_pro_user(user=target)
        payload = {"user_id": target.id, "pro": pro}
        write_audit_log(
            request,
            action="admin.user.pro.grant",
            resource_type="user",
            resource_id=str(target.id),
            status_code=200,
            response_payload={
                **payload,
                "trial_id": trial.id,
                "previous_status": previous_status,
                "new_status": trial.status,
                "expires_at": trial.expires_at.isoformat() if trial.expires_at else None,
                "note": note,
                "operator_user_id": getattr(request.user, "id", None),
            },
        )
        return success_response(payload, msg="updated", code=0, status_code=status.HTTP_200_OK)


class AdminUserProRecycleView(APIView):
    permission_classes = [AdminCodePermission]
    required_permission_code = "button:user:pro:recycle"

    @transaction.atomic
    def post(self, request, user_id: int):
        scope = scope_for_request(request, self.required_permission_code) & {HEALTH}
        target = get_object_or_404(users_for_scopes(User.objects.all(), scope), pk=user_id)
        serializer = AdminUserProRecycleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        note = serializer.validated_data.get("note", "")
        try:
            trial, previous_status = TrialService.admin_recycle_user_trial(user=target, note=note)
        except ValueError as exc:
            return error_response(msg=str(exc), code=40001, status_code=status.HTTP_400_BAD_REQUEST)

        _send_membership_pro_notification(
            request=request,
            user_id=target.id,
            business_scene="membership.pro_trial.revoked",
            title="试用已收回",
            body="你的 Pro 模型试用权限已被收回。",
            business_id=str(trial.id),
            channels=[
                NotificationMessage.Channel.APNS,
                NotificationMessage.Channel.EMAIL,
            ],
            status_value="expired",
            application_id=None,
        )

        pro = TrialService.build_pro_summary(user=target)
        pro["is_pro"] = ProEntitlementResolver.is_pro_user(user=target)
        payload = {"user_id": target.id, "pro": pro}
        write_audit_log(
            request,
            action="admin.user.pro.recycle",
            resource_type="user",
            resource_id=str(target.id),
            status_code=200,
            response_payload={
                **payload,
                "trial_id": trial.id,
                "previous_status": previous_status,
                "new_status": trial.status,
                "expires_at": trial.expires_at.isoformat() if trial.expires_at else None,
                "note": note,
                "operator_user_id": getattr(request.user, "id", None),
            },
        )
        return success_response(payload, msg="updated", code=0, status_code=status.HTTP_200_OK)


class AdminDeviceListView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request):
        queryset = admin_devices(request).select_related("user").order_by("-last_seen", "-id")
        query = (request.query_params.get("q") or "").strip()
        if query:
            queryset = queryset.filter(
                Q(device_id__icontains=query)
                | Q(bundle_id__icontains=query)
                | Q(device_name__icontains=query)
                | Q(user__username__icontains=query)
                | Q(user__email__icontains=query)
            )

        user_id = (request.query_params.get("user_id") or "").strip()
        if user_id.isdigit():
            queryset = queryset.filter(user_id=int(user_id))

        revoked = (request.query_params.get("is_revoked") or "").strip()
        if revoked in {"true", "false"}:
            queryset = queryset.filter(is_revoked=(revoked == "true"))

        page, page_size = pagination(request)
        paginator = Paginator(queryset, page_size)
        page_obj = paginator.get_page(page)
        payload = {
            "items": AdminDeviceSerializer(page_obj.object_list, many=True).data,
            "pagination": {
                "page": page_obj.number,
                "page_size": page_size,
                "total": paginator.count,
                "total_pages": paginator.num_pages,
            },
        }
        return success_response(payload, msg="success", code=0, status_code=status.HTTP_200_OK)


class AdminDeviceRevokeView(APIView):
    permission_classes = [AdminCodePermission]
    required_permission_code = "button:user:device:revoke"

    def post(self, request, device_id: int):
        target = get_object_or_404(admin_devices(request, self.required_permission_code).select_related("user"), pk=device_id)
        serializer = AdminDeviceRevokeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target.is_revoked = serializer.validated_data["is_revoked"]
        target.save(update_fields=["is_revoked", "last_seen"])
        payload = AdminDeviceSerializer(target).data
        write_audit_log(
            request,
            action="admin.user.device.revoke.update",
            resource_type="trusted_device",
            resource_id=str(target.id),
            status_code=200,
            response_payload=payload,
        )
        return success_response(payload, msg="updated", code=0, status_code=status.HTTP_200_OK)


class AdminDeactivationListView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request):
        queryset = AccountDeactivation.objects.select_related("user").filter(user__in=admin_users(request)).order_by("-requested_at", "-id")
        query = (request.query_params.get("q") or "").strip()
        if query:
            queryset = queryset.filter(
                Q(user__username__icontains=query)
                | Q(user__email__icontains=query)
                | Q(request_id__icontains=query)
            )
        state = (request.query_params.get("state") or "").strip()
        if state:
            queryset = queryset.filter(state=state)
        page, page_size = pagination(request)
        paginator = Paginator(queryset, page_size)
        page_obj = paginator.get_page(page)
        payload = {
            "items": AdminDeactivationSerializer(page_obj.object_list, many=True).data,
            "pagination": {
                "page": page_obj.number,
                "page_size": page_size,
                "total": paginator.count,
                "total_pages": paginator.num_pages,
            },
        }
        return success_response(payload, msg="success", code=0, status_code=status.HTTP_200_OK)


class AdminDeactivationAuditListView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request, deactivation_id: int):
        row = get_object_or_404(AccountDeactivation, user__in=admin_users(request), pk=deactivation_id)
        audits = AccountDeactivationAudit.objects.filter(deactivation=row).order_by("-created_at", "-id")
        payload = AdminDeactivationAuditSerializer(audits, many=True).data
        return success_response(payload, msg="success", code=0, status_code=status.HTTP_200_OK)


class AdminDeactivationCancelView(APIView):
    permission_classes = [AdminCodePermission]
    required_permission_code = "button:user:deactivation:cancel"

    @transaction.atomic
    def post(self, request, deactivation_id: int):
        row = get_object_or_404(AccountDeactivation.objects.select_for_update(), user__in=admin_users(request, self.required_permission_code), pk=deactivation_id)
        if row.state in {
            AccountDeactivation.DeactivationState.COMPLETED,
            AccountDeactivation.DeactivationState.CANCELLED,
        }:
            return success_response(
                {"deactivation_id": row.id, "state": row.state, "detail": "already_terminal"},
                msg="noop",
                code=0,
                status_code=status.HTTP_200_OK,
            )
        row.state = AccountDeactivation.DeactivationState.CANCELLED
        row.cancelled_at = timezone.now()
        row.save(update_fields=["state", "cancelled_at"])
        AccountDeactivationAudit.objects.create(
            deactivation=row,
            action=AccountDeactivationAudit.AuditAction.CANCELLED,
            request_id=(getattr(request, "request_id", "") or ""),
            details={"by_admin_user_id": getattr(request.user, "id", None)},
        )
        payload = AdminDeactivationSerializer(row).data
        write_audit_log(
            request,
            action="admin.user.deactivation.cancel",
            resource_type="account_deactivation",
            resource_id=str(row.id),
            status_code=200,
            response_payload=payload,
        )
        return success_response(payload, msg="updated", code=0, status_code=status.HTTP_200_OK)


class AdminDeactivationRetryView(APIView):
    permission_classes = [AdminCodePermission]
    required_permission_code = "button:user:deactivation:retry"

    @transaction.atomic
    def post(self, request, deactivation_id: int):
        row = get_object_or_404(AccountDeactivation.objects.select_for_update(), user__in=admin_users(request, self.required_permission_code), pk=deactivation_id)
        if row.state == AccountDeactivation.DeactivationState.CANCELLED:
            return error_response(msg="cannot_retry_cancelled", code=40001, status_code=status.HTTP_400_BAD_REQUEST)
        if row.state == AccountDeactivation.DeactivationState.COMPLETED:
            return success_response(
                {"deactivation_id": row.id, "state": row.state, "detail": "already_completed"},
                msg="noop",
                code=0,
                status_code=status.HTTP_200_OK,
            )

        row.state = AccountDeactivation.DeactivationState.SCHEDULED
        row.failed_at = None
        row.error_message = ""
        row.save(update_fields=["state", "failed_at", "error_message"])
        process_deactivation_task.delay(row.id, getattr(request, "request_id", "") or "")
        payload = AdminDeactivationSerializer(row).data
        write_audit_log(
            request,
            action="admin.user.deactivation.retry",
            resource_type="account_deactivation",
            resource_id=str(row.id),
            status_code=202,
            response_payload=payload,
        )
        return success_response(payload, msg="queued", code=0, status_code=status.HTTP_202_ACCEPTED)
