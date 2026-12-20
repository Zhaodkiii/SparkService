from celery import shared_task
from notification_center.business_alerts import BusinessAlert, deliver_alert
from .models import Event
from .notifications import MESSAGES


def resolve_customization(event_id):
    event = Event.objects.select_related('request__owner').filter(pk=event_id).first()
    if not event or event.action not in MESSAGES:
        return None
    obj = event.request
    reason = ''
    if obj.deleted_at:
        reason = 'unavailable'
    elif obj.last_read_sequence >= event.sequence:
        reason = 'already_seen'
    elif event.action == 'info_requested' and obj.status != 'needs_info':
        reason = 'superseded'
    elif (event.action in ('delivered', 'redelivered', 'delivery_rolled_back')
          and str(obj.current_delivery_id) != event.details.get('delivery_id')):
        reason = 'superseded'
    elif event.action == 'pending_reminder' and obj.status not in ('needs_info', 'delivered'):
        reason = 'superseded'
    elif obj.status in ('cancelled', 'rejected') and event.action not in ('cancelled', 'rejected'):
        reason = 'superseded'
    body, action = MESSAGES[event.action]
    return BusinessAlert(event, obj, reason, '专属定制', body, action,
                         {'request_id': str(obj.pk), 'delivery_id': event.details.get('delivery_id')},
                         f'custom-{obj.pk}', 'DIARY_CUSTOMIZATION')


@shared_task
def dispatch_notification(intent_id, event_id):
    deliver_alert(intent_id, event_id, 'diary.customization', resolve_customization)
