from decimal import Decimal
from datetime import timedelta
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from billing.models import BillingIdentity, MembershipSnapshot
from common.exceptions import APIError

from .models import ProductionControl, ProductionCall, ProductionLedger, ProductionPolicy, ProductionTask, ProductionWindow
from .services import adjust, expire_account_calls, points, report, reset_quota


class UsageAccountingTests(TestCase):
    def setUp(self):
        ProductionControl.objects.get_or_create(pk=1)
        self.user = get_user_model().objects.create_user(username="usage")
        from accounts.models import SocialIdentity
        SocialIdentity.objects.create(user=self.user, provider="device", provider_uid="quota-test",
                                      bundle_id=settings.TRAVEL_BUNDLE_ID)
        self.admin = get_user_model().objects.create_superuser(username="usage-admin", password="test")
        self.policy = ProductionPolicy.objects.create(short_limit_points=100, weekly_limit_points=500)
        self.task = ProductionTask.objects.create(account=self.user, attempt_key=uuid.uuid4(), input_digest="a" * 64)
        now = timezone.now()
        self.windows = [
            ProductionWindow.objects.create(account=self.user, policy=self.policy, kind=kind, limit_points=limit,
                                            starts_at=now, ends_at=now + timedelta(hours=hours))
            for kind, limit, hours in (("short", 100, 5), ("weekly", 500, 168))
        ]
        self.rate = dict(category="text_ai", mode="tokens", input_rate="1", cached_input_rate="0.5",
                         output_rate="2", minimum_charge="0.2")
        self.call = ProductionCall.objects.create(id=uuid.uuid4(), task=self.task, policy=self.policy,
            short_window=self.windows[0], weekly_window=self.windows[1], rate=self.rate,
            scene="diary.layout", model="test", category="text_ai", budget=10,
            usage_due_at=now + timedelta(minutes=7))
        self.usage = dict(input_tokens=1000, cached_input_tokens=500, output_tokens=500)

    def report(self, event=None, usage=None, state="failed"):
        return report(self.user, self.task.pk, self.call.pk, event or uuid.uuid4(), state,
                      self.usage if usage is None else usage, "provider-request")

    def used(self):
        return list(ProductionWindow.objects.order_by("pk").values_list("used_points", flat=True))

    def test_failed_with_usage_charges_both_once(self):
        event = uuid.uuid4()
        self.report(event)
        self.report(event)
        self.report()
        self.assertEqual(self.used(), [Decimal("1.75")] * 2)
        self.assertEqual(ProductionLedger.objects.count(), 1)

    def test_failed_without_usage_gets_minimum_and_late_usage_replaces_estimate(self):
        event = uuid.uuid4()
        self.report(event, {})
        self.report(event, {})
        self.assertEqual(self.used(), [Decimal("0.2")] * 2)
        self.report()
        self.assertEqual(self.used(), [Decimal("1.75")] * 2)
        self.assertEqual(list(ProductionLedger.objects.order_by("pk").values_list("event", flat=True)),
                         ["charge", "measurement_adjustment"])

    def test_timeout_and_reset_keep_call_on_original_windows(self):
        self.call.usage_due_at = timezone.now() - timedelta(seconds=1)
        self.call.save(update_fields=["usage_due_at"])
        reset_quota(self.admin, self.user, uuid.uuid4(), "weekly", "test")
        expire_account_calls(self.user)
        expire_account_calls(self.user)
        self.assertEqual(self.used(), [Decimal("0.2")] * 2)
        self.assertLessEqual(ProductionWindow.objects.get(pk=self.windows[1].pk).ends_at, timezone.now())

    def test_image_supports_native_output_tokens_and_image_count(self):
        image = dict(self.rate, category="image_ai")
        self.assertEqual(points(image, {"output_tokens": 1500}, {}), Decimal(3))
        image.update(mode="images", image_rates={"2K": "1.7"})
        self.assertEqual(points(image, {"generated_images": 2}, {"size": "2K"}), Decimal("3.4"))

    def test_admin_correction_idempotent(self):
        self.report()
        event = uuid.uuid4()
        after = adjust(self.call.pk, event, 2, dict(input_tokens=0, output_tokens=500), "source checked")
        adjust(self.call.pk, event, 2, dict(input_tokens=0, output_tokens=500), "source checked")
        self.assertEqual(after.usage_source, "admin_verified")
        self.assertEqual(self.used(), [Decimal(1)] * 2)

    def test_user_quota_exposes_percentage_without_internal_points(self):
        api = APIClient()
        api.force_authenticate(self.user)
        self.report()
        response = api.get("/api/v1/ai-production/quota/")
        self.assertEqual(response.status_code, 200)
        window = response.data["data"]["windows"][0]
        self.assertAlmostEqual(window["remaining_ratio"], 0.825)
        self.assertNotIn("used_points", window)

    def test_admin_publishes_model_rates_idempotently(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        body = dict(name="Text and image", free_weekly_limit_points="10", short_limit_points="100", weekly_limit_points="500",
                    publish_key=str(uuid.uuid4()), reason="test", rates={"model": self.rate})
        for _ in range(2):
            result = api.post("/api/admin/v1/ai-production/", body, format="json")
            self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(ProductionPolicy.objects.filter(name=body["name"]).count(), 1)


    def test_quota_reset_excludes_health_accounts(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        health = get_user_model().objects.create_user(username="health-reader")
        response = api.post(f"/api/admin/v1/ai-production/users/{health.pk}/reset/", {
            "request_key": str(uuid.uuid4()), "scope": "both", "expected_plan": "free", "reason": "test",
        }, format="json")
        self.assertEqual(response.status_code, 404)

    def test_users_list_requires_positive_charge_history_even_after_reset(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        url = "/api/admin/v1/ai-production/users/"

        self.assertEqual(api.get(url, {"q": self.user.pk}).data["data"]["items"], [])
        self.report()
        reset_quota(self.admin, self.user, uuid.uuid4(), "weekly", "test")

        data = api.get(url, {"page_size": 1}).data["data"]
        self.assertEqual(data["pagination"]["total"], 1)
        self.assertEqual([item["id"] for item in data["items"]], [self.user.pk])
        self.assertTrue(all(w["remaining_ratio"] == 1 for w in data["items"][0]["windows"]))
        self.assertEqual(api.get(url, {"q": self.admin.username}).data["data"]["items"], [])

    def test_membership_changes_keep_weekly_usage_and_original_call_windows(self):
        from .services import quota

        self.call.short_window = None
        self.call.plan_at_authorization = "free"
        self.call.save(update_fields=["short_window", "plan_at_authorization"])
        identity = BillingIdentity.objects.create(account=self.user, rc_project_id=settings.TRAVEL_REVENUECAT_PROJECT_ID,
                                                  wallet_domain="production")
        now = timezone.now()
        member = MembershipSnapshot.objects.create(identity=identity, verified_at=now, needs_sync=False,
                                                   active_until=now + timedelta(hours=1))
        self.report()
        self.assertEqual(self.used(), [Decimal(0), Decimal("1.75")])
        pro = quota(self.user)
        self.assertEqual(pro["plan"], "pro")
        self.assertEqual([w["kind"] for w in pro["windows"]], ["short", "weekly"])
        self.assertAlmostEqual(pro["windows"][1]["remaining_ratio"], 1 - 1.75 / 500)
        member.active_until = now - timedelta(seconds=1)
        member.save(update_fields=["active_until"])
        free = quota(self.user)
        self.assertEqual(free["plan"], "free")
        self.assertEqual(free["windows"][0]["starts_at"], pro["windows"][1]["starts_at"])
        self.assertAlmostEqual(free["windows"][0]["remaining_ratio"], 0.825)
        with self.assertRaises(APIError):
            reset_quota(self.admin, self.user, uuid.uuid4(), "short", "test")
        member.needs_sync = True
        member.save(update_fields=["needs_sync"])
        self.assertEqual(quota(self.user)["plan"], "free")
        member.active_until = now + timedelta(hours=1)
        member.save(update_fields=["active_until"])
        self.assertEqual(quota(self.user)["plan"], "pro")
        self.assertEqual(self.used(), [Decimal(0), Decimal("1.75")])
        member.verified_at = now - timedelta(hours=25)
        member.save(update_fields=["verified_at"])
        self.assertIsNone(quota(self.user)["plan"])

    def test_pending_call_blocks_weekly_reset(self):
        with self.assertRaises(APIError):
            reset_quota(self.admin, self.user, uuid.uuid4(), "weekly", "test")
        self.windows[1].refresh_from_db()
        self.assertGreater(self.windows[1].ends_at, timezone.now())

class PositiveBalanceAdmissionTests(TestCase):
    def setUp(self):
        from ai_runtime.models import Release, Binding
        self.user=get_user_model().objects.create_user(username='positive-balance')
        ProductionControl.objects.get_or_create(pk=1)
        rate=dict(category='text_ai',mode='tokens',input_rate='0.05',cached_input_rate='0.01',output_rate='0.15',minimum_charge='0.05',max_input_tokens=128000,max_output_tokens=8192,usage_timeout_seconds=420)
        self.policy=ProductionPolicy.objects.create(free_weekly_limit_points=10,rates={'model':rate})
        self.task=ProductionTask.objects.create(account=self.user,attempt_key=uuid.uuid4(),input_digest='a'*64)
        release=Release.objects.create(sequence=1,request_key=uuid.uuid4(),snapshot={'scenes':{'diary.layout':{'model_id':'model','adapter_id':'text','parameters':{'max_output_tokens':4096}}}})
        Binding.objects.create(task=self.task,release=release,required_scenes=['diary.layout'],capabilities={})
        self.window=ProductionWindow.objects.create(account=self.user,kind='weekly',starts_at=timezone.now()-timedelta(hours=1),ends_at=timezone.now()+timedelta(days=6),policy=self.policy,limit_points=10,used_points='9.999999')
    def authorize(self):
        from unittest.mock import patch
        from .services import authorize
        with patch('ai_runtime.services.channel'),patch('ai_runtime.services.enforce_control'):
            return authorize(self.user,self.task.pk,uuid.uuid4(),'diary.layout','a'*64,{'max_output_tokens':4096})
    def test_last_fraction_admitted_then_full_actual_usage_blocks_next(self):
        call=self.authorize()
        self.assertGreater(call.budget,10-Decimal(self.window.used_points))
        report(self.user,self.task.pk,call.pk,uuid.uuid4(),'failed',{'input_tokens':1000,'output_tokens':1000},'')
        self.window.refresh_from_db()
        self.assertGreater(self.window.used_points,10)
        with self.assertRaises(APIError):self.authorize()
        from .services import quota
        q=quota(self.user,admin=True)
        self.assertEqual(q['windows'][0]['remaining_ratio'],0)
        self.assertGreater(Decimal(q['windows'][0]['overage_points']),0)
    def test_zero_and_overdrawn_block(self):
        for used in [10,11]:
            self.window.used_points=used;self.window.save()
            with self.assertRaises(APIError):self.authorize()
    def test_pending_call_still_blocks(self):
        self.authorize()
        with self.assertRaises(APIError):self.authorize()
