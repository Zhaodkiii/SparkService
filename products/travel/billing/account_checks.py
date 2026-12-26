from .models import WalletSession


def deactivate(*, user, now):
    # Retain all reconciliation records.
    return {"wallet.sessions": WalletSession.objects.filter(identity__account=user).delete()[0]}
