"""Read-only view of the active file-managed notification configuration."""
from django.conf import settings
from rest_framework.views import APIView

from backoffice.scope import Identity, scope_for_request
from shared.permissions import AdminOnlyPermission
from common.response import success_response
from notification_center.channels import binding_overview


class ApplicationOverviewView(APIView):
    permission_classes = [AdminOnlyPermission]

    def get(self, request):
        scopes = scope_for_request(request, "menu:system:applications")
        applications = {
            bundle: {"bundle_id": bundle, "identity_scope": Identity.resolve(bundle), "bindings": []}
            for bundle in sorted(settings.ACCOUNT_IDENTITY_SCOPE_ALIASES)
            if Identity.resolve(bundle) in scopes
        }
        for binding in binding_overview(applications):
            applications[binding.pop("bundle_id")]["bindings"].append(binding)
        return success_response({"items": list(applications.values())})
