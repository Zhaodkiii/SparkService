"""Durable per-account ordering for sync commits.

Allocate while holding a row lock through the *outermost* commit. A MySQL
AUTO_INCREMENT ID alone cannot provide this guarantee: transaction B could
commit first, advancing the reader beyond transaction A's still invisible ID.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings
from django.db import models, transaction


class ChatSyncClock(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True)
    position = models.PositiveBigIntegerField(default=0)


_current = ContextVar("chat_sync_clock", default=None)


def lock_clock(user_id, using="default"):
    active = _current.get()
    if active and active.pk == user_id and active._state.db == using:
        return active
    clock, _ = ChatSyncClock.objects.using(using).select_for_update().get_or_create(user_id=user_id)
    return clock


@contextmanager
def write_batch(user_id, using="default"):
    """One lock and one clock update for an HTTP batch, even with many blocks."""
    active = _current.get()
    if active and active.pk == user_id and active._state.db == using:
        yield active
        return
    with transaction.atomic(using=using):
        clock = lock_clock(user_id, using)
        start = clock.position
        token = _current.set(clock)
        try:
            yield clock
            if clock.position != start:
                clock.save(using=using, update_fields=["position"])
        finally:
            _current.reset(token)


def issue(clock):
    clock.position += 1
    return clock.position


class SyncQuerySet(models.QuerySet):
    def bulk_create(self, objs, *args, **kwargs):
        rows = list(objs)
        with transaction.atomic(using=self.db):
            by_owner = {}
            for row in rows:
                by_owner.setdefault(row.user_id, []).append(row)
            for owner in sorted(by_owner):
                with write_batch(owner, self.db) as clock:
                    for row in by_owner[owner]:
                        row.sync_seq = issue(clock)
            return super().bulk_create(rows, *args, **kwargs)


class SyncedRow(models.Model):
    # Before this migration existing rows form a static baseline at sequence
    # zero. Page through this baseline by PK; no full-table data rewrite.
    sync_seq = models.PositiveBigIntegerField(default=0, db_default=0, editable=False)
    objects = SyncQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is not None:
            if not fields:
                return
            kwargs["update_fields"] = set(fields) | {"sync_seq"}
        using = kwargs.get("using") or self._state.db or "default"
        with write_batch(self.user_id, using) as clock:
            self.sync_seq = issue(clock)
            return super().save(*args, **kwargs)
