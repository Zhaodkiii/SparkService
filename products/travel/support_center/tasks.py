from celery import shared_task
from notification_center.business_alerts import BusinessAlert, deliver_alert
from .models import Message


def resolve_feedback(event_id):
    event = Message.objects.select_related('ticket__owner').filter(pk=event_id).first()
    if not event:
        return None
    ticket = event.ticket
    reason = ''
    if event.redacted:
        reason = 'unavailable'
    elif ticket.read_sequence >= event.sequence:
        reason = 'already_seen'
    elif ticket.status == 'closed' and ticket.last_user_sequence > event.sequence:
        reason = 'superseded'
    return BusinessAlert(event, ticket, reason, '帮助与反馈', '你的反馈有新回复，请打开查看',
                         'open_support_ticket', {'ticket_id': str(ticket.pk)},
                         f'support-{ticket.pk}', 'SUPPORT_FEEDBACK')


@shared_task
def dispatch_notification(intent_id, event_id):
    deliver_alert(intent_id, event_id, 'support.feedback', resolve_feedback)


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True, max_retries=5)
def cleanup_support_data(self):
    from django.core.management import call_command
    call_command('cleanup_support',execute=True)
