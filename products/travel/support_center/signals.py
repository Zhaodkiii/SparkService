from datetime import timedelta
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from .models import Attachment, HelpImage, GarbageObject


@receiver(pre_delete, sender=Attachment)
@receiver(pre_delete, sender=HelpImage)
def retain_object_cleanup(sender, instance, using, **kwargs):
    # Store a durable tombstone before cascading account/data deletion removes the object's metadata.
    # A client holding a signed PUT can still upload after an account cascade.
    valid_until = getattr(
        instance, "expires_at", None
    ) or instance.created_at + timedelta(minutes=30)
    GarbageObject.objects.using(using).get_or_create(
        key=instance.key, defaults={"available_at": valid_until + timedelta(minutes=5)}
    )
