import re
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from support_center.models import (
    Attachment,
    Ticket,
    Config,
    GarbageObject,
    HelpImage,
    Article,
    ArticleVersion,
    Operation,
)
from infrastructure.storage.oss import bucket
from infrastructure.storage.cleanup import drain


def image_references():
    result = set()
    for model, field in (
        (Article, "draft"),
        (Article, "published"),
        (ArticleVersion, "content"),
    ):
        for content in model.objects.values_list(field, flat=True).iterator():
            result.update(
                value.lower()
                for value in re.findall(
                    r"support-image:([0-9a-fA-F-]{36})", content.get("body", "")
                )
            )
    return result


def remove_object(item):
    match = re.fullmatch(
        r"traveldiary/(support/[0-9]+|support-help)/([0-9a-f-]{36})", item.key
    )
    if not match:
        raise ValueError("Unexpected cleanup key")
    model = HelpImage if match[1] == "support-help" else Attachment
    if model.objects.filter(pk=match[2]).exists():
        raise ValueError("Object still referenced")
    bucket().delete_object(item.key)


class Command(BaseCommand):
    help = "回收未绑定截图和超过保留期的已结束工单；默认仅预览，--execute 执行"

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **o):
        config = Config.objects.filter(pk="traveldiary").first()
        days = config.retention_days if config else 180
        now = timezone.now()
        cutoff = now - timedelta(days=days)
        old = Ticket.objects.filter(status="closed", updated_at__lt=cutoff)
        assets = (
            Attachment.objects.select_related("message")
            .filter(
                Q(message__isnull=True, created_at__lt=now - timedelta(hours=24))
                | Q(message__ticket__in=old)
                | Q(message__redacted=True)
            )
            .order_by("id")[:1000]
        )
        count = 0
        for a in assets:
            if o["execute"]:
                with transaction.atomic():
                    # Same ticket->attachment lock order as replies. A concurrent reopen must be seen before removal.
                    locked_ticket = None
                    if a.message_id:
                        locked_ticket = (
                            Ticket.objects.select_for_update()
                            .filter(pk=a.message.ticket_id)
                            .first()
                        )
                    current = (
                        Attachment.objects.select_for_update().filter(pk=a.pk).first()
                    )
                    if not current:
                        continue
                    bound = current.message
                    if current.message_id != a.message_id:
                        continue  # Claimed after this batch was scanned.
                    removable = (
                        not bound
                        or bound.redacted
                        or (
                            locked_ticket
                            and locked_ticket.status == "closed"
                            and locked_ticket.updated_at < cutoff
                        )
                    )
                    if not removable:
                        continue
                    current.delete()
            count += 1
        if o["execute"]:
            # Recheck under a ticket lock; do not purge a ticket reopened after the scan.
            for pk in old.values_list("pk", flat=True)[:1000]:
                with transaction.atomic():
                    ticket = (
                        Ticket.objects.select_for_update()
                        .filter(pk=pk, status="closed", updated_at__lt=cutoff)
                        .first()
                    )
                    if (
                        ticket
                        and not ticket.messages.filter(
                            attachments__isnull=False
                        ).exists()
                    ):
                        Operation.objects.filter(result_id=pk).delete()
                        ticket.delete()
        referenced = image_references()
        stale = HelpImage.objects.exclude(pk__in=referenced).filter(
            created_at__lt=now - timedelta(hours=24)
        )
        if o["execute"]:
            for pk in stale.values_list("pk", flat=True)[:1000]:
                with transaction.atomic():
                    image = HelpImage.objects.select_for_update().filter(pk=pk).first()
                    if not image:
                        continue
                    marker = f"support-image:{pk}"
                    if not (
                        Article.objects.filter(
                            Q(draft__body__icontains=marker)
                            | Q(published__body__icontains=marker)
                        ).exists()
                        or ArticleVersion.objects.filter(
                            content__body__icontains=marker
                        ).exists()
                    ):
                        image.delete()
            # The pre_delete receiver commits a tombstone together with metadata.
            transaction.on_commit(
                lambda: drain(GarbageObject, remove_object, limit=1000)
            )
        self.stdout.write(
            f"{'已处理' if o['execute'] else '待处理'}附件 {count} 项；保留期 {days} 天"
        )
