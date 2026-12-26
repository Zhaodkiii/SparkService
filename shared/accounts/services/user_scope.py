"""Filter account records by product without coupling callers to admin views."""

from django.db.models import Exists, OuterRef, Q
from accounts.models import SocialIdentity
from .identity_scope_service import IdentityScopeService as Identity

HEALTH, TRAVEL = Identity.HEALTH, Identity.TRAVEL


def users_for_scopes(queryset, scopes):
    if not scopes:
        return queryset.none()
    if scopes == {HEALTH, TRAVEL}:
        return queryset
    scope = next(iter(scopes))
    ids = SocialIdentity.objects.filter(user_id=OuterRef("pk"))
    accepted = Identity.bundles_for(scope)
    queryset = queryset.filter(~Exists(ids.exclude(bundle_id__in=accepted)))
    imported = Q(is_active=False) & Identity.imported_travel_match()
    if scope == TRAVEL:
        return queryset.filter(Exists(ids) | imported)
    return queryset.filter(~imported)
