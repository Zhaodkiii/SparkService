"""Member-scoped archive edits and standalone recheck plans."""

from decimal import Decimal

from django.db import transaction
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from common.response import error_response, success_response
from medical.models import Member, MemberMedicalProfile, MemberRecheckPlan
from medical.serializers import MemberMedicalProfileSerializer
from medical.services.member_permission_gate import MemberPermissionGate


class MetricsInput(serializers.Serializer):
    weight_kg = serializers.DecimalField(max_digits=6, decimal_places=2, required=False,
                                         min_value=Decimal("0.1"), max_value=Decimal("1000"))
    height_cm = serializers.DecimalField(max_digits=5, decimal_places=2, required=False,
                                         min_value=Decimal("0.1"), max_value=Decimal("350"))
    sleep_hours = serializers.DecimalField(max_digits=4, decimal_places=2, required=False,
                                           min_value=Decimal("0"), max_value=Decimal("24"))

    def validate(self, attrs):
        if not attrs or set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("expected_metrics_only")
        return attrs


class RecheckSerializer(serializers.ModelSerializer):
    request_id = serializers.UUIDField()
    interval_count = serializers.IntegerField(min_value=1, max_value=99, default=1)
    reminder_days = serializers.IntegerField(min_value=0, max_value=30, default=0)
    interval_unit = serializers.ChoiceField(choices=MemberRecheckPlan.Interval.choices, default="once")
    department = serializers.CharField(max_length=64, allow_blank=True, default="")
    note = serializers.CharField(max_length=50, allow_blank=True, default="")

    class Meta:
        model = MemberRecheckPlan
        fields = ("id", "member_id", "request_id", "title", "department", "start_date", "interval_unit",
                  "interval_count", "reminder_days", "note", "active", "updated_at")
        read_only_fields = ("id", "member_id", "active", "updated_at")

    def validate(self, attrs):
        if attrs["interval_unit"] == "once" and attrs["interval_count"] != 1:
            raise serializers.ValidationError({"interval_count": "single_event_requires_one"})
        return attrs


class MemberMetricsAPI(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def patch(self, request, member_id):
        try:
            MemberPermissionGate.require_edit(request.user, member_id)
        except PermissionError:
            return error_response(msg="permission_denied", status_code=403)

        serializer = MetricsInput(data=request.data)
        if not serializer.is_valid():
            return error_response(msg="invalid_metrics", data=serializer.errors)
        data = serializer.validated_data

        # Serialize creation too, even when a member has no profile yet.
        member = Member.objects.select_for_update().get(pk=member_id)
        # Match the profile that complete-data returns for this shared archive.
        profile = (MemberMedicalProfile.objects.select_for_update()
                   .filter(member=member).order_by("-updated_at", "-id").first())
        if profile is None:
            # A soft-deleted row occupies the unique key. Reset it to defaults
            # instead of exposing data from the former profile.
            previous = MemberMedicalProfile.all_objects.filter(member=member, user_id=member.user_id).first()
            profile = MemberMedicalProfile(member=member, user_id=member.user_id)
            if previous:
                profile.id = previous.id
                profile.created_at = previous.created_at
        if "sleep_hours" in data:
            profile.sleep_hours = float(data["sleep_hours"])
        metrics = {key: format(data[key].normalize(), "f") for key in ("weight_kg", "height_cm") if key in data}
        if metrics:
            profile.extra = {**(profile.extra or {}), **metrics}
        profile.save()
        return success_response(MemberMedicalProfileSerializer(profile, context={"request": request}).data)


class MemberRecheckPlansAPI(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, member_id):
        try:
            MemberPermissionGate.require_access(request.user, member_id)
        except PermissionError:
            return error_response(msg="permission_denied", status_code=403)
        plans = MemberRecheckPlan.objects.filter(member_id=member_id).order_by("-active", "start_date", "id")
        return success_response({"items": RecheckSerializer(plans, many=True).data})

    @transaction.atomic
    def post(self, request, member_id):
        try:
            MemberPermissionGate.require_create(request.user, member_id)
        except PermissionError:
            return error_response(msg="permission_denied", status_code=403)
        serializer = RecheckSerializer(data=request.data)
        if not serializer.is_valid():
            return error_response(msg="invalid_recheck_plan", data=serializer.errors)
        data = dict(serializer.validated_data)
        plan, created = MemberRecheckPlan.all_objects.get_or_create(
            user=request.user, member_id=member_id, request_id=data.pop("request_id"), defaults=data,
        )
        if not created and (plan.is_deleted or any(getattr(plan, k) != v for k, v in data.items())):
            return error_response(msg="request_id_conflict", status_code=409)
        return success_response(RecheckSerializer(plan).data)


class MemberRecheckPlanDetailAPI(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def patch(self, request, member_id, plan_id):
        try:
            MemberPermissionGate.require_edit(request.user, member_id)
        except PermissionError:
            return error_response(msg="permission_denied", status_code=403)
        if not isinstance(request.data, dict) or set(request.data) != {"active"} or type(request.data["active"]) is not bool:
            return error_response(msg="expected_active_boolean")
        plan = MemberRecheckPlan.objects.select_for_update().filter(member_id=member_id, pk=plan_id).first()
        if plan is None:
            return error_response(msg="plan_not_found", status_code=404)
        if plan.active != request.data["active"]:
            plan.active = request.data["active"]
            plan.save(update_fields=["active", "updated_at"])
        return success_response(RecheckSerializer(plan).data)
