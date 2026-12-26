"""Indexed sync cursors, separate from the backward timeline boundary."""
import base64
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from django.db.models import Q
from django.utils.dateparse import parse_datetime

from common.exceptions import APIError


@dataclass(frozen=True)
class ChangeFeed:
    owner: int
    scope: str

    @property
    def threads(self):
        return self.scope == "threads"

    def encode(self, sequence, pk):
        raw = f"{self.owner}/{self.scope}/{sequence}/{pk}".encode("ascii")
        return "v3:" + base64.urlsafe_b64encode(raw).decode("ascii")

    def decode(self, cursor):
        try:
            if not cursor.startswith("v3:") or len(cursor) > 256:
                raise ValueError
            raw = base64.b64decode(cursor[3:], altchars=b"-_", validate=True).decode("ascii")
            owner, scope, seq, key = raw.split("/")
            if owner != str(self.owner) or scope != self.scope:
                raise ValueError
            position = int(seq)
            pk = uuid.UUID(key) if self.threads else int(key)
            if not 0 <= position < 2**63 or (not self.threads and not 0 <= pk < 2**63):
                raise ValueError
            return position, pk
        except (ValueError, OverflowError) as exc:
            raise APIError("invalid_sync_cursor", code=40034, status_code=400) from exc

    def head(self, queryset):
        # Do not lock readers. State changes become visible with their clock
        # increment. Read the head BEFORE reading the first timeline page.
        last = queryset.order_by("-sync_seq", "-id").values_list("sync_seq", "pk").first()
        return self.encode(*last) if last else self.encode(0, uuid.UUID(int=0) if self.threads else 0)

    def page(self, queryset, cursor, limit):
        if cursor:
            seq, pk = self.decode(cursor)
            queryset = queryset.filter(Q(sync_seq__gt=seq) | Q(sync_seq=seq, pk__gt=pk))
        rows = list(queryset.order_by("sync_seq", "pk")[:limit + 1])
        page = rows[:limit]
        if page:
            cursor = self.encode(page[-1].sync_seq, page[-1].pk)
        elif not cursor:
            # A concurrent write after an empty read must still be delivered.
            cursor = self.encode(0, uuid.UUID(int=0) if self.threads else 0)
        return page, {"cursor": cursor, "has_more": len(rows) > limit}


def _encode_cursor(*, dt: datetime, tie_breaker: str) -> str:
    """Timeline boundary or legacy timestamp checkpoint."""
    payload = {"ts": dt.astimezone(timezone.utc).isoformat(), "id": tie_breaker}
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    token = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return f"v2:{token}"


def _decode_cursor(cursor: str | None) -> tuple[datetime | None, str | None]:
    """Parse a timeline key or pre-v3 timestamp checkpoint."""
    if cursor is None or cursor == "":
        return None, None

    if cursor.startswith("v2:"):
        token = cursor[3:]
        try:
            padding = "=" * (-len(token) % 4)
            raw = base64.urlsafe_b64decode((token + padding).encode("ascii"))
            payload = json.loads(raw.decode("utf-8"))
            ts = payload.get("ts")
            tie = payload.get("id")
            dt = _normalize_cursor(ts)
            if dt is None:
                return None, None
            return dt, str(tie) if tie is not None else None
        except Exception:
            return None, None

    # 兼容旧 cursor，仅包含时间戳。
    return _normalize_cursor(cursor), None


def _normalize_cursor(cursor: str | None) -> datetime | None:
    if cursor is None or cursor == "":
        return None

    as_datetime = parse_datetime(cursor)
    if as_datetime is not None:
        if as_datetime.tzinfo is None:
            return as_datetime.replace(tzinfo=timezone.utc)
        return as_datetime

    try:
        value = float(cursor)
        if value > 10_000_000_000:
            value = value / 1000
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except Exception:
        return None


def history_requested(params):
    return params.get("latest") == "1" or "before" in params


def _history_page(queryset, params, limit, *, threads=False, feed=None):
    """Read the delta watermark BEFORE the timeline. Concurrent changes may
    appear twice, but are never skipped by advancing to a newer watermark.
    The backward key is deliberately distinct from the forward sync cursor.
    """
    before = params.get("before")
    if "cursor" in params or before == "":
        raise APIError("invalid_history_cursor", code=40033, status_code=400)
    timestamp = "server_updated_at" if threads else "created_at"
    ordering = ["-is_pinned"] if threads else []
    cursor = None
    if before is None and feed:
        cursor = feed.head(queryset)
    elif before is None:
        head = queryset.order_by("-server_updated_at", "-id").values_list("server_updated_at", "id").first()
        if head:
            cursor = _encode_cursor(dt=head[0], tie_breaker=str(head[1]))
    else:
        prefix, _, token = before.partition(":")
        try:
            if prefix not in (("t0", "t1") if threads else ("m",)) or not token.startswith("v2:"):
                raise ValueError
            dt, tie = _decode_cursor(token)
            if dt is None or not tie:
                raise ValueError
            pk = uuid.UUID(tie) if threads else int(tie)
            if not threads and not 0 < pk < 2**63:
                raise ValueError
        except (ValueError, OverflowError, TypeError) as exc:
            raise APIError("invalid_history_cursor", code=40033, status_code=400) from exc
        earlier = Q(**{timestamp + "__lt": dt}) | Q(**{timestamp: dt, "id__lt": pk})
        if threads:
            if prefix == "t1":
                earlier = Q(is_pinned=False) | (Q(is_pinned=True) & earlier)
            else:
                earlier &= Q(is_pinned=False)
        queryset = queryset.filter(earlier)
    page = list(queryset.order_by(*ordering, "-" + timestamp, "-id")[:limit + 1])
    more = len(page) > limit
    page = page[:limit]
    previous = None
    if more:
        last = page[-1]
        prefix = ("t1" if last.is_pinned else "t0") if threads else "m"
        previous = prefix + ":" + _encode_cursor(dt=getattr(last, timestamp), tie_breaker=str(last.pk))
    page.reverse()
    return page, {"cursor": cursor, "before": previous, "has_more": more, "history_supported": True}


def read_page(queryset, params, limit, *, owner, scope):
    feed = ChangeFeed(owner, scope) if params.get("v") == "3" else None
    if history_requested(params):
        return _history_page(queryset, params, limit, threads=scope == "threads", feed=feed)
    cursor = params.get("cursor")
    if feed:
        return feed.page(queryset, cursor, limit)
    return _legacy_page(queryset, cursor, limit)


def _legacy_page(queryset, cursor, limit):
    # Existing clients keep their original timestamp checkpoint until upgrade.
    dt, tie = _decode_cursor(cursor)
    if dt is not None:
        newer = Q(server_updated_at__gt=dt)
        if tie is not None:
            newer |= Q(server_updated_at=dt, id__gt=tie)
        queryset = queryset.filter(newer)
    rows = list(queryset.order_by("server_updated_at", "id")[:limit + 1])
    page = rows[:limit]
    if page:
        cursor = _encode_cursor(dt=page[-1].server_updated_at, tie_breaker=str(page[-1].id))
    return page, {"cursor": cursor, "has_more": len(rows) > limit}
