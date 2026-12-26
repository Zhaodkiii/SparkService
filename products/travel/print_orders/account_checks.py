"""Account closure checks owned by order fulfillment."""

from .models import Order, PaymentAttempt, PaymentRefund


def pending_orders(user):
    blockers = []
    orders = Order.objects.filter(owner=user)
    if (
        orders.exclude(state__in=("draft", "cancelled", "completed")).exists()
        or orders.filter(after_sale_state="open").exists()
        or orders.filter(state="draft", payment_state="paid").exists()
    ):
        blockers.append("print_fulfillment")
    if PaymentAttempt.objects.filter(
        order__owner=user, active_slot__isnull=False
    ).exists():
        blockers.append("print_payment")
    if (
        PaymentRefund.objects.filter(attempt__order__owner=user)
        .exclude(state="success")
        .exists()
    ):
        blockers.append("print_refund")
    return blockers
