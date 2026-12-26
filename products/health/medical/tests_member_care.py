from uuid import uuid4

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from medical.models import Member, MemberMedicalProfile, MemberRecheckPlan, UserMemberBinding


class MemberCareTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="care_owner")
        self.client.force_authenticate(self.user)
        self.member = Member.objects.create(user=self.user, name="A")
        self.binding = UserMemberBinding.objects.create(user=self.user, member=self.member)
        root = f"/api/v1/medical/members/{self.member.id}/"
        self.metrics = root + "metrics/"
        self.plans = root + "recheck-plans/"
        self.payload = {
            "request_id": str(uuid4()), "title": "复查", "interval_unit": "month",
            "start_date": "2024-01-31", "interval_count": 2,
        }

    def test_merge_profile_preserves_other_fields_and_owner(self):
        first = self.client.patch(self.metrics, {"height_cm": 180.5}, format="json")
        self.assertEqual(first.status_code, 200, first.content)
        editor = User.objects.create_user(username="care_editor")
        UserMemberBinding.objects.create(user=editor, member=self.member, role="editor")
        self.client.force_authenticate(editor)
        result = self.client.patch(self.metrics, {"weight_kg": 60, "sleep_hours": 7.5}, format="json")
        self.assertEqual(result.status_code, 200, result.content)
        profile = MemberMedicalProfile.objects.get(member=self.member)
        self.assertEqual(profile.user_id, self.user.id)
        self.assertEqual(profile.extra, {"height_cm": "180.5", "weight_kg": "60"})
        self.assertEqual(profile.sleep_hours, 7.5)

    def test_new_profile_does_not_reveal_deleted_content(self):
        profile = MemberMedicalProfile.objects.create(user=self.user, member=self.member, notes="old")
        profile.soft_delete()
        result = self.client.patch(self.metrics, {"sleep_hours": 7.5}, format="json")
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(MemberMedicalProfile.objects.get(member=self.member).notes, "")

    def test_invalid_metrics_never_create_profile(self):
        for data in [{}, {"member": 1}, {"weight_kg": -1}, {"sleep_hours": 25}, {"height_cm": 1.235}]:
            self.assertEqual(self.client.patch(self.metrics, data, format="json").status_code, 400)
        self.assertFalse(MemberMedicalProfile.objects.exists())

    def test_request_replay_conflict_and_deactivation(self):
        initial = self.client.post(self.plans, self.payload, format="json")
        self.assertEqual(initial.status_code, 200, initial.content)
        row = initial.json()["data"]
        self.assertEqual(row["request_id"], self.payload["request_id"])
        self.assertEqual(self.client.post(self.plans, self.payload, format="json").json()["data"], row)
        conflict = self.client.post(self.plans, {**self.payload, "title": "other"}, format="json")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(MemberRecheckPlan.objects.count(), 1)
        url = f'{self.plans}{row["id"]}/'
        self.assertEqual(self.client.patch(url, {"active": False}, format="json").status_code, 200)
        replay = self.client.post(self.plans, self.payload, format="json")
        self.assertFalse(replay.json()["data"]["active"])
        items = self.client.get(self.plans).json()["data"]["items"]
        self.assertEqual(items, [replay.json()["data"]])

    def test_member_boundary(self):
        row = self.client.post(self.plans, self.payload, format="json").json()["data"]
        other = Member.objects.create(user=self.user, name="B")
        UserMemberBinding.objects.create(user=self.user, member=other)
        other_url = f'/api/v1/medical/members/{other.pk}/recheck-plans/'
        self.assertEqual(self.client.get(other_url).json()["data"]["items"], [])
        patch = self.client.patch(f'{other_url}{row["id"]}/', {"active": False}, format="json")
        self.assertEqual(patch.status_code, 404)
        self.binding.role = "viewer"
        self.binding.save()
        self.assertEqual(self.client.get(self.plans).status_code, 200)
        self.assertEqual(self.client.patch(self.metrics, {"sleep_hours": 8}, format="json").status_code, 403)
        self.assertEqual(self.client.post(self.plans, self.payload, format="json").status_code, 403)
        self.assertEqual(self.client.patch(f'{self.plans}{row["id"]}/', {"active": False}, format="json").status_code, 403)
        self.binding.status = "revoked"
        self.binding.save()
        self.assertEqual(self.client.get(self.plans).status_code, 403)

    def test_report_required_if_identifier_supplied_and_viewer_cannot_save(self):
        root = f"/api/v1/medical/members/{self.member.pk}/exam-archive/"
        for identifier in ["bad-id", 999]:
            response = self.client.post(root + "confirmed-abnormal-items/",
                                        {"health_exam_report_id": identifier}, format="json")
            self.assertEqual(response.status_code, 404)
        self.binding.role = "viewer"
        self.binding.save()
        for action in ("confirmed-abnormal-items/", "ai-plan/"):
            response = self.client.post(root + action, {"mode": "baseline"}, format="json")
            self.assertEqual(response.status_code, 403)

    def test_shared_profile_cannot_be_moved_out_of_readonly_archive(self):
        profile = MemberMedicalProfile.objects.create(user=self.user, member=self.member)
        editor = User.objects.create_user(username="care_viewer")
        self.client.force_authenticate(editor)
        UserMemberBinding.objects.create(user=editor, member=self.member, role="viewer")
        other = Member.objects.create(user=editor, name="B")
        UserMemberBinding.objects.create(user=editor, member=other)
        response = self.client.patch(f"/api/v1/medical/member-medical-profiles/{profile.pk}/",
                                     {"member": other.pk}, format="json")
        self.assertEqual(response.status_code, 403)
        profile.refresh_from_db()
        self.assertEqual(profile.member_id, self.member.pk)
