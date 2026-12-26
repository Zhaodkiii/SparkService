"""Pure bundle lookup shared by account identities and channel configuration."""
from django.conf import settings

HEALTH = "cn.Zhaodk.Health"
TRAVEL = "cn.zhaodk.TravelDiary"


def resolve(bundle_id):
    normalized = (bundle_id or "").strip()
    if not normalized:
        return ""
    aliases = getattr(settings, "ACCOUNT_IDENTITY_SCOPE_ALIASES", None) or {}
    return aliases.get(normalized, normalized)
