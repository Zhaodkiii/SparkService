"""Post-commit invalidations. A bulk sync request emits one hint, never one per row."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from chat_sync.events import ChatSyncNotifier
from chat_sync.models import ChatMessage
from chat_sync.sequence import write_batch


@dataclass
class SyncChanges:
    user_id: int
    thread_ids: set[str] = field(default_factory=set)
    message_ids: set[str] = field(default_factory=set)
    kinds: set[str] = field(default_factory=set)
    latest: datetime | None = None

    def add(self, thread_id, timestamp, kind, message_id=None):
        self.thread_ids.add(str(thread_id))
        self.kinds.add(kind)
        if message_id:
            self.message_ids.add(str(message_id))
        if self.latest is None or self.latest < timestamp:
            self.latest = timestamp

    def enqueue(self):
        if self.latest is not None:
            transaction.on_commit(self.publish, robust=True)

    def publish(self):
        ChatSyncNotifier.notify_user_sync(
            user_id=self.user_id, cursor=self.latest.isoformat(),
            message_ids=sorted(self.message_ids), thread_ids=sorted(self.thread_ids),
            change=next(iter(self.kinds)) if len(self.kinds) == 1 else "mixed",
        )


_batch: ContextVar[SyncChanges | None] = ContextVar("chat_sync_batch", default=None)


@contextmanager
def sync_transaction(user_id):
    """Only the outer HTTP batch may publish. Validation failures roll back all writes."""
    with write_batch(user_id):
        changes = SyncChanges(user_id)
        token = _batch.set(changes)
        try:
            yield changes
            changes.enqueue()
        finally:
            _batch.reset(token)


@receiver(post_save, sender=ChatMessage)
def on_chat_message_saved(sender, instance: ChatMessage, raw=False, **kwargs):
    if raw:
        return
    batch = _batch.get()
    standalone = batch is None or batch.user_id != instance.user_id
    if standalone:
        batch = SyncChanges(instance.user_id)
    batch.add(instance.thread_id, instance.server_updated_at, "messages", instance.server_message_id)
    if standalone:
        batch.enqueue()
