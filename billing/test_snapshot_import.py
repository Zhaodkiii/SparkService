import json
from pathlib import Path
from django.contrib.auth import get_user_model
from django.core.management.base import CommandError
from django.conf import settings
from django.test import TestCase
from accounts.models import SocialIdentity, TravelImportMap
from accounts.services.identity_scope_service import IdentityScopeService as Scope
from billing.models import BillingIdentity, WalletSnapshot
from billing.management.commands.import_travel_snapshot import load


class SnapshotImportTests(TestCase):
    def setUp(self):
        self.rows = json.loads((Path(__file__).parent/'fixtures/travel_wallet_synthetic.json').read_text())
        for row in self.rows:
            if 'rc_project_id' in row['fields']:
                row['fields']['rc_project_id'] = settings.TRAVEL_REVENUECAT_PROJECT_ID
        self.health = get_user_model().objects.create(username='health', pk=41)
        self.user = get_user_model().objects.create(username='travel')
        SocialIdentity.objects.create(user=self.user, bundle_id=Scope.TRAVEL,provider='device',provider_uid='fixture')
        self.mapping = TravelImportMap.objects.create(batch_id='A', model_label='auth.user',
            source_pk='41',target_pk=str(self.user.pk),identity_scope=Scope.TRAVEL)

    def test_rehearse_apply_repeat_and_detect_changes(self):
        load(self.rows, 'B', False)
        self.assertFalse(BillingIdentity.objects.exists())
        load(self.rows, 'B', True)
        self.assertEqual(BillingIdentity.objects.get().account, self.user)
        self.assertEqual(WalletSnapshot.objects.get().provider_balance,100)
        self.assertEqual(load(self.rows, 'C', True), {'unchanged':2})
        WalletSnapshot.objects.update(provider_balance=90)
        with self.assertRaises(CommandError):
            load(self.rows, 'D', True)

    def test_mapping_must_reference_a_travel_owner(self):
        self.mapping.target_pk = str(self.health.pk)
        self.mapping.save()
        with self.assertRaises(CommandError):
            load(self.rows,'B',True)
        self.assertFalse(BillingIdentity.objects.exists())

    def test_different_project_and_sessions_rejected(self):
        self.rows[1]['fields']['rc_project_id']='other'
        with self.assertRaises(CommandError):
            load(self.rows,'B',True)
        with self.assertRaises(CommandError):
            load([{'model':'billing.walletsession','pk':'temporary'}],'B',True)
