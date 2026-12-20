"""The same user namespace protects new attachment uploads and registration."""
from accounts.services.identity_scope_service import IdentityScopeService as Scope


def travel_owner(user):
    return Scope.scope_for_user(user) == Scope.TRAVEL


def attachment_prefix(user):
    root = 'traveldiary/attachments' if travel_owner(user) else 'SparkClient'
    return f'{root}/users/{user.pk}/'


def valid_attachment_key(user, key):
    return (key.startswith(attachment_prefix(user)) and '\\' not in key
            and all(part not in ('', '.', '..') for part in key.split('/')))
