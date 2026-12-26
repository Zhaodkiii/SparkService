"""Health membership boundary for identity and entitlement operations."""

import logging
from .identity_service import RevenueCatIdentityConflict, RevenueCatIdentityService
from .ownership_service import RevenueCatSubscriptionOwnershipService
from .pro_entitlement_resolver import ProEntitlementResolver


class Membership:
    @staticmethod
    def prepare_login(*, user, request_id):
        try:
            RevenueCatIdentityService.ensure_identity(user=user)
        except RevenueCatIdentityConflict:
            logging.getLogger("accounts.flow").warning(
                "auth.revenuecat.identity_conflict",
                extra={"user_id": user.id, "request_id": request_id},
            )

    @staticmethod
    def is_pro_user(*, user):
        return ProEntitlementResolver.is_pro_user(user=user)

    @staticmethod
    def tombstone_user(*, user):
        return RevenueCatSubscriptionOwnershipService.tombstone_user(user=user)
