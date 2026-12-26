from django.apps import AppConfig


class PrintOrdersConfig(AppConfig):
    name = "print_orders"

    def ready(self):
        from billing.events import membership_processed
        membership_processed.connect(grant_gift, dispatch_uid="print_orders.membership_gift")


def grant_gift(sender, identity, data, **kwargs):
    from .campaigns import annual_gift
    annual_gift(identity, data)
