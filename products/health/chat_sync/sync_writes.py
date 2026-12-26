"""Account-ordered sync commands. Delayed snapshots preserve sibling blocks."""
import uuid
from datetime import datetime, timezone

from django.utils.dateparse import parse_datetime

from chat_sync.contracts import BlockContractError, decode_block
from chat_sync.models import ChatMessage, ChatMessageBlock, ChatThread, ChatThreadPreferences
from chat_sync.sequence import issue, write_batch
from chat_sync.signals import sync_transaction
from common.exceptions import APIError


def _extract_image_delivery_mode_from_attachments(attachments: list) -> str | None:
    for item in attachments:
        if isinstance(item, dict) is False:
            continue
        if item.get("type") not in ("image_url", "image"):
            continue
        raw = item.get("imageDeliveryModeRaw")
        if isinstance(raw, str):
            trimmed = raw.strip()
            if trimmed:
                return trimmed
    return None


def _to_message_push_ack(message: ChatMessage) -> dict:
    return {
        "client_message_id": str(message.client_message_id),
        "server_message_id": message.server_message_id,
        "server_updated_at": message.server_updated_at.isoformat(),
        "sync_seq": message.sync_seq,
    }


def _to_block_push_ack(message: ChatMessage, block_id) -> dict:
    return {
        "client_message_id": str(message.client_message_id),
        "block_id": str(block_id),
        "server_updated_at": message.server_updated_at.isoformat(),
        "sync_seq": message.sync_seq,
    }


def _normalize_delivery_state(state: str) -> str:
    if state in (ChatMessage.DeliveryState.PENDING, ChatMessage.DeliveryState.SENDING):
        return ChatMessage.DeliveryState.SENT
    if state in ChatMessage.DeliveryState.values:
        return state
    return ChatMessage.DeliveryState.SENT


def _block_value(raw: dict, snake: str, camel: str | None = None, default=None):
    if snake in raw:
        return raw.get(snake)
    if camel is not None and camel in raw:
        return raw.get(camel)
    return default


def _block_datetime(raw: dict, key: str, fallback: datetime) -> datetime:
    value = _block_value(raw, key, _snake_to_camel(key))
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        parsed = parse_datetime(value)
        if parsed is not None:
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=timezone.utc)
            return parsed
    return fallback


def _snake_to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part[:1].upper() + part[1:] for part in tail)


def _upsert_message_blocks(*, user, thread: ChatThread, message: ChatMessage, blocks: list[dict]) -> bool:
    """A missing block is not a deletion. Both full packets and patches are joins by ID."""
    changed = False
    for raw in blocks:
        try:
            block_id = uuid.UUID(str(raw.get("id")))
            local_revision = int(raw.get("revision") or 0)
            if not (0 <= local_revision <= 2**63 - 1):
                raise ValueError
        except (TypeError, ValueError, OverflowError) as exc:
            raise APIError("invalid_block_identity", code=40023, status_code=400) from exc
        existing = ChatMessageBlock.objects.select_for_update().filter(id=block_id).first()
        if existing is not None:
            if existing.message_id != message.pk:
                raise APIError("block_id_conflict", code=40904, status_code=409,
                               details={"block_id": str(block_id)})
            if existing.revision >= local_revision:
                continue
        incoming_status = _block_value(raw, "status", default=ChatMessageBlock.Status.READY) or ChatMessageBlock.Status.READY
        if existing is not None and existing.status == ChatMessageBlock.Status.READY and incoming_status in (ChatMessageBlock.Status.PENDING, ChatMessageBlock.Status.STREAMING):
            continue
        raw_kind = _block_value(raw, "kind")
        raw_node_role = _block_value(raw, "node_role", "nodeRole")
        raw_payload = _block_value(raw, "payload") or {}
        try:
            canonical = decode_block({"kind": raw_kind, "node_role": raw_node_role, "payload": raw_payload, "anchor": _block_value(raw, "anchor")})
        except BlockContractError as exc:
            raise APIError(
                msg=exc.code,
                code=40022,
                status_code=400,
                details={"block_id": block_id, "block_index": exc.block_index},
            ) from exc
        kind = canonical.kind
        node_role = canonical.node_role
        payload = canonical.payload

        defaults = {
            "kind": kind,
            "status": incoming_status,
            "revision": local_revision,
            "order_key": _block_value(raw, "order_key", "orderKey"),
            "tool_call_id": _block_value(raw, "tool_call_id", "toolCallId") or "",
            "parent_tool_call_id": _block_value(raw, "parent_tool_call_id", "parentToolCallID") or "",
            "parent_block_id": _block_value(raw, "parent_block_id", "parentBlockID"),
            "node_role": node_role,
            "anchor": _block_value(raw, "anchor"),
            "payload": payload,
            "created_at": _block_datetime(raw, "created_at", message.created_at),
            "updated_at": _block_datetime(raw, "updated_at", message.created_at),
        }
        if existing is None:
            ChatMessageBlock.objects.create(
                user=user, id=block_id, thread=thread, message=message, **defaults,
            )
        else:
            for key, value in defaults.items():
                setattr(existing, key, value)
            existing.save(update_fields=[*defaults, "server_updated_at"])
        changed = True
    return changed


def _require_live(thread):
    if thread.is_deleted:
        raise APIError("thread_deleted", code=40902, status_code=409,
                       details={"thread_id": str(thread.pk)})


def _locked_thread(user, thread_id, *, create):
    qs = ChatThread.objects.select_for_update()
    if create:
        thread, created = qs.get_or_create(id=thread_id, defaults={"user": user})
        if thread.user_id != user.pk:
            raise APIError("thread_id_conflict", code=40901, status_code=409,
                           details={"thread_id": str(thread_id)})
    else:
        thread = qs.filter(user=user, pk=thread_id).first()
        if thread is None:
            raise APIError("thread_not_found", code=40401, status_code=404,
                           details={"thread_id": str(thread_id)})
        created = False
    _require_live(thread)
    return thread, created


def _apply_block(user, thread, client_message_id, block):
    message = ChatMessage.objects.select_for_update().filter(
        user=user, client_message_id=client_message_id, thread=thread
    ).first()
    if message is None:
        raise APIError("message_not_found", code=40402, status_code=404,
                       details={"client_message_id": str(client_message_id)})
    changed = not message.tombstone and _upsert_message_blocks(
        user=user, thread=thread, message=message, blocks=[block],
    )
    if changed:
        message.save(update_fields=["server_updated_at"])
    return message, changed


def _upsert_message_block_update(*, user, thread_id, client_message_id, block):
    with sync_transaction(user.pk):
        thread, _ = _locked_thread(user, thread_id, create=False)
        message, changed = _apply_block(user, thread, client_message_id, block)
        if changed:
            thread.save(update_fields=["updated_at", "server_updated_at"])
        return message


def _initial_thread_settings(thread, payload):
    """Legacy clients can send a message before the thread metadata arrives."""
    thread.current_model_name = (payload.get("thread_current_model_name") or "").strip()
    thread.system_prompt = payload.get("thread_system_prompt", payload.get("thread_role_prompt"))
    thread.image_delivery_mode = _extract_image_delivery_mode_from_attachments(payload.get("attachments") or [])
    for field in ("temperature", "top_p", "max_tokens", "max_messages"):
        value = payload.get("thread_" + field)
        if value is not None:
            setattr(thread, field, max(1, value) if field == "max_messages" else value)


def _apply_message(user, thread, payload):
    # Envelope identity and original ordering are immutable. Replays may contribute
    # newer blocks or advance read/deletion state, never rewind the envelope.
    metadata = {
        "attachments": payload.get("attachments") or [],
        "reasoning_content": payload.get("reasoning_content"),
        "reasoning_duration_ms": payload.get("reasoning_duration_ms"),
        "reasoning_expanded": payload.get("reasoning_expanded"),
        "reasoning_visibility": payload.get("reasoning_visibility"),
    }
    message, created = ChatMessage.objects.select_for_update().get_or_create(
        user=user,
        client_message_id=payload["client_message_id"],
        defaults={
            "thread": thread,
            "role": payload["role"],
            "model_name": (payload.get("model_name") or "").strip(),
            "server_message_id": payload.get("server_message_id") or str(uuid.uuid4()),
            "delivery_state": _normalize_delivery_state(payload["delivery_state"]),
            "created_at": payload["created_at"],
            "tombstone": payload.get("tombstone", False) or (
                thread.cleared_through is not None and payload["created_at"] <= thread.cleared_through
            ),
            "metadata": metadata,
        },
    )
    if message.thread_id != thread.pk or message.role != payload["role"]:
        raise APIError("message_id_conflict", code=40903, status_code=409,
                       details={"client_message_id": str(message.client_message_id)})
    if message.tombstone:
        return message, created
    fields = []
    if payload.get("tombstone"):
        message.tombstone = True
        fields.append("tombstone")
    elif _upsert_message_blocks(user=user, thread=thread, message=message, blocks=payload["blocks"]):
        fields.append("server_updated_at")
    if payload["delivery_state"] == ChatMessage.DeliveryState.READ and message.delivery_state == ChatMessage.DeliveryState.SENT:
        message.delivery_state = ChatMessage.DeliveryState.READ
        fields.append("delivery_state")
    if not created and fields:
        message.save(update_fields=set(fields) | {"server_updated_at"})
    return message, created or bool(fields)


def push_messages(user, messages, updates):
    # Lock threads in deterministic order before writing any messages. Each
    # touched thread is updated once, and acknowledgements use final versions.
    with sync_transaction(user.pk):
        create_ids = {item["thread_id"] for item in messages}
        all_ids = create_ids | {item["thread_id"] for item in updates}
        threads = {}
        fresh = set()
        for tid in sorted(all_ids):
            thread, created = _locked_thread(user, tid, create=tid in create_ids)
            threads[tid] = thread
            if created:
                fresh.add(tid)
        changed_threads = set()
        latest = {}
        for item in messages:
            tid = item["thread_id"]
            if tid in fresh:
                _initial_thread_settings(threads[tid], item)
                fresh.remove(tid)
            message, changed = _apply_message(user, threads[tid], item)
            latest[message.client_message_id] = message
            if changed:
                changed_threads.add(tid)
        for item in updates:
            tid = item["thread_id"]
            message, changed = _apply_block(user, threads[tid], item["client_message_id"], item["block"])
            latest[message.client_message_id] = message
            if changed:
                changed_threads.add(tid)
        for tid in changed_threads:
            threads[tid].save()
        return (
            [_to_message_push_ack(latest[mid]) for mid in dict.fromkeys(m["client_message_id"] for m in messages)],
            [_to_block_push_ack(latest[m["client_message_id"]], m["block"]["id"]) for m in updates],
        )


def push_threads(user, payloads):
    with sync_transaction(user.pk) as changes:
        threads = {}
        for item in sorted(payloads, key=lambda row: row["thread_id"]):
            tid = item["thread_id"]
            thread, created = _locked_thread(user, tid, create=True)
            fields = {
                "title": item.get("title") or thread.title or "New Chat",
                "scenario": item["scenario"],
                "is_pinned": item["is_pinned"],
                "pinned_at": item.get("pinned_at") if item["is_pinned"] else None,
            }
            for field in ("patient_id", "member_id", "image_delivery_mode"):
                if field in item:
                    fields[field] = item[field] or None
            for field in ("icon_name", "icon_color_name", "current_model_name"):
                if field in item:
                    fields[field] = (item[field] or "").strip()
            for field in ("temperature", "top_p", "max_tokens", "max_messages"):
                if item.get(field) is not None:
                    fields[field] = max(item[field], 1) if field == "max_messages" else item[field]
            prompt = item.get("system_prompt")
            if prompt is None:
                prompt = item.get("role_prompt")
            if prompt is not None:
                fields["role_prompt"] = prompt
            if item["is_deleted"]:
                fields.update(is_deleted=True, deleted_at=item.get("deleted_at") or datetime.now(timezone.utc))
            changed = [key for key, value in fields.items() if getattr(thread, key) != value]
            if changed:
                for key in changed:
                    setattr(thread, key, fields[key])
                thread.save(update_fields=[*changed, "updated_at", "server_updated_at"])
            if changed or created:
                changes.add(tid, thread.server_updated_at, "deleted" if thread.is_deleted else "threads")
            threads[tid] = thread
        return [threads[item["thread_id"]] for item in payloads]


def delete_threads(user, requested_ids):
    """Deletion wins even if a delayed first upload arrives after the delete ACK."""
    with sync_transaction(user.pk) as changes:
        now = datetime.now(timezone.utc)
        for tid in sorted(set(requested_ids)):
            thread, created = ChatThread.objects.select_for_update().get_or_create(
                pk=tid, defaults={"user": user, "is_deleted": True, "deleted_at": now},
            )
            if thread.user_id != user.pk or (thread.is_deleted and not created):
                continue
            if not created:
                thread.is_deleted = True
                thread.deleted_at = now
                thread.save(update_fields=["is_deleted", "deleted_at", "updated_at", "server_updated_at"])
            changes.add(tid, thread.server_updated_at, "deleted")
    return list(dict.fromkeys(map(str, requested_ids)))


def clear_messages(user, thread_id, through):
    """The cutoff is monotonic. A retry cannot delete newer messages."""
    with sync_transaction(user.pk) as changes:
        thread, _ = _locked_thread(user, thread_id, create=True)
        if thread.cleared_through and through <= thread.cleared_through:
            return thread.cleared_through, 0
        affected = ChatMessage.objects.filter(
            thread=thread, user=user, created_at__lte=through, tombstone=False,
        )
        if thread.cleared_through:
            affected = affected.filter(created_at__gt=thread.cleared_through)
        with write_batch(user.pk) as clock:
            count = affected.update(tombstone=True, server_updated_at=datetime.now(timezone.utc), sync_seq=issue(clock))
        ChatThreadPreferences.objects.filter(
            thread=thread, active_head_message__created_at__lte=through,
        ).update(active_head_message=None)
        thread.cleared_through = through
        thread.save(update_fields=["cleared_through", "updated_at", "server_updated_at"])
        changes.add(thread_id, thread.server_updated_at, "cleared")
        return thread.cleared_through, count
