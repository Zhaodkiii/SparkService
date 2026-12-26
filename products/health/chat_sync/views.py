import logging
import uuid
from io import BytesIO

from django.db.models import F, Max, Prefetch, Q
from rest_framework.parsers import FormParser, JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from chat_sync.ai_models.event import ChatUsageRecord
from chat_sync.ai_models.run import TERMINAL_RUN_STATUSES
from chat_sync.contracts import BlockContractError, decode_block
from chat_sync.models import ChatMessage, ChatMessageBlock, ChatRun, ChatThread
from chat_sync.serializers import (
    ChatClearRequestSerializer,
    ChatPushRequestSerializer,
    ChatThreadDeleteRequestSerializer,
    ChatThreadPushRequestSerializer,
)
from chat_sync.sync_reads import history_requested, read_page
from chat_sync.sync_writes import clear_messages, delete_threads, push_messages, push_threads
from common.exceptions import APIError
from common.response import success_response

logger = logging.getLogger("chat_sync.sync")


def _to_payload(message: ChatMessage) -> dict:
    metadata = {} if message.tombstone else (message.metadata or {})
    return {
        "thread_id": str(message.thread_id),
        "role": message.role,
        "model_name": message.model_name or None,
        "client_message_id": str(message.client_message_id),
        "server_message_id": message.server_message_id,
        "delivery_state": message.delivery_state,
        "created_at": message.created_at.isoformat(),
        "server_updated_at": message.server_updated_at.isoformat(),
        "sync_seq": message.sync_seq,
        "tombstone": message.tombstone,
        "attachments": metadata.get("attachments") or [],
        # Invalid legacy rows are intentionally not migrated or reshaped. They
        # are omitted from the wire response so one stale block cannot turn the
        # whole history request into HTTP 500; all newly written blocks are
        # rejected before persistence and remain strictly iOS-compatible.
        "blocks": [] if message.tombstone else [item for block in message.blocks.all() if (item := _block_to_payload(block)) is not None],
        "reasoning_content": metadata.get("reasoning_content"),
        "reasoning_duration_ms": metadata.get("reasoning_duration_ms"),
        "reasoning_expanded": metadata.get("reasoning_expanded"),
        "reasoning_visibility": metadata.get("reasoning_visibility"),
        "usage_summary": _usage_summary_for_message(message),
        "turn_summary": _turn_summary_for_message(message),
    }


def _turn_summary_for_message(message: ChatMessage) -> dict | None:
    """Project a public Run summary for Activity timing. Extra JSON keys are
    ignored by iOS Codable; duration_ms is omitted when the server cannot
    compute a reliable interval.
    """
    if message.role != "assistant":
        return None
    for run in message.ai_assistant_runs.all():
        duration_ms = None
        if run.status in TERMINAL_RUN_STATUSES and run.started_at and run.finished_at:
            duration_ms = max(0, int((run.finished_at - run.started_at).total_seconds() * 1000))
        return {
            "run_id": str(run.id),
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "duration_ms": duration_ms,
            "regenerate_allowed": run.status in TERMINAL_RUN_STATUSES,
            "delete_allowed": True,
            "usage": None,
        }
    return None


def _usage_summary_for_message(message: ChatMessage) -> dict | None:
    """Project a safe, Web-facing token usage summary from the Run Usage record.

    Model names and token counts are not secrets; keys, URLs and billing amounts
    are intentionally excluded. A message without a completed Run simply omits
    the field (None), preserving iOS backward compatibility.
    """
    if message.role != "assistant":
        return None
    for run in message.ai_assistant_runs.all():
        try:
            usage = run.usage
        except ChatUsageRecord.DoesNotExist:
            continue
        return {
            "model": usage.model or None,
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "reasoning_tokens": usage.reasoning_tokens,
            "model_calls": usage.model_calls,
            "tool_calls": usage.tool_calls,
        }
    return None


def _block_to_payload(block: ChatMessageBlock) -> dict | None:
    # Sync is the iOS wire contract. There is deliberately no legacy projection
    # or database migration path: invalid rows are rejected instead of being
    # silently converted into a second message model.
    stored = block.payload if isinstance(block.payload, dict) else {}
    # iOS Sync historically persisted the complete Codable block envelope in
    # this JSON column.  The wire model is still exactly one iOS block shape;
    # select its nested payload before validating and projecting it.
    if isinstance(stored.get("payload"), dict):
        raw = {
            "node_role": stored.get("node_role"),
            "payload": stored.get("payload"),
            "anchor": stored.get("anchor"),
        }
    else:
        raw = {"kind": block.kind, "node_role": block.node_role, "payload": stored, "anchor": block.anchor}
    try:
        canonical = decode_block(raw)
    except BlockContractError as exc:
        logger.warning(
            "chat sync omitted invalid block id=%s message_id=%s code=%s",
            block.id,
            block.message_id,
            exc.code,
        )
        return None
    kind, payload, node_role, anchor = canonical.kind, canonical.payload, canonical.node_role, canonical.anchor
    return {
        "id": str(block.id),
        "kind": kind,
        "status": block.status,
        "revision": block.revision,
        "order_key": block.order_key,
        "tool_call_id": block.tool_call_id or None,
        "parent_tool_call_id": block.parent_tool_call_id or None,
        "parent_block_id": str(block.parent_block_id) if block.parent_block_id else None,
        "node_role": node_role,
        "anchor": anchor,
        "payload": payload,
        "created_at": block.created_at.isoformat(),
        "updated_at": block.updated_at.isoformat(),
    }


def _to_thread_payload(thread: ChatThread) -> dict:
    return {
        "thread_id": str(thread.id),
        "title": thread.title,
        "scenario": thread.scenario,
        "current_model_name": thread.current_model_name or None,
        "temperature": thread.temperature,
        "top_p": thread.top_p,
        "max_tokens": thread.max_tokens,
        "max_messages": thread.max_messages,
        "role_prompt": thread.role_prompt,
        "system_prompt": thread.system_prompt,
        "image_delivery_mode": thread.image_delivery_mode,
        "icon_name": thread.icon_name or None,
        "icon_color_name": thread.icon_color_name or None,
        "is_pinned": thread.is_pinned,
        "pinned_at": thread.pinned_at.isoformat() if thread.pinned_at else None,
        "patient_id": str(thread.patient_id) if thread.patient_id else None,
        "member_id": thread.member_id,
        "is_deleted": thread.is_deleted,
        "cleared_through": thread.cleared_through.isoformat() if thread.cleared_through else None,
        "deleted_at": thread.deleted_at.isoformat() if thread.deleted_at else None,
        "updated_at": thread.updated_at.isoformat(),
        "server_updated_at": thread.server_updated_at.isoformat(),
        "sync_seq": thread.sync_seq,
    }


def _message_payloads(user, page):
    from file_manager.chat_links import refresh_chat_downloads

    payload = [_to_payload(item) for item in page]
    refresh_chat_downloads(user, payload)
    return payload


class ChatPushFormParser(FormParser):
    """Some older clients send a JSON object with a form content type."""

    def parse(self, stream, media_type=None, parser_context=None):
        raw = stream.read()
        if raw.lstrip().startswith((b"{", b"[")):
            return JSONParser().parse(BytesIO(raw), parser_context=parser_context)
        return super().parse(BytesIO(raw), media_type, parser_context)


class ChatSyncPushView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [
        ChatPushFormParser if parser is FormParser else parser
        for parser in APIView.parser_classes
    ]

    def post(self, request):
        request_id = request.headers.get("X-Request-ID", "-")
        serializer = ChatPushRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        messages_payload = serializer.validated_data["messages"]
        block_updates_payload = serializer.validated_data["block_updates"]
        logger.info(
            "chat push start request_id=%s user_id=%s messages=%s block_updates=%s content_type=%s",
            request_id,
            getattr(request.user, "id", "-"),
            len(messages_payload),
            len(block_updates_payload),
            request.content_type,
        )
        if not messages_payload and not block_updates_payload:
            logger.info("chat push skipped(empty) request_id=%s", request_id)
            return success_response(
                {"accepted_messages": [], "accepted_block_updates": []},
                msg="ok",
                code=0,
            )

        accepted_messages, accepted_block_updates = push_messages(
            request.user, messages_payload, block_updates_payload
        )
        logger.info(
            "chat push success request_id=%s user_id=%s accepted_messages=%s accepted_block_updates=%s",
            request_id,
            request.user.id,
            len(accepted_messages),
            len(accepted_block_updates),
        )

        return success_response(
            {
                "accepted_messages": accepted_messages,
                "accepted_block_updates": accepted_block_updates,
            },
            msg="ok",
            code=0,
        )


class ChatSyncThreadHeadView(APIView):
    """返回指定会话在服务端最新消息时间戳（仅未软删线程可查询）。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        request_id = request.headers.get("X-Request-ID", "-")
        thread_id_raw = request.query_params.get("thread_id")
        logger.info(
            "chat thread-head start request_id=%s user_id=%s thread_id=%s",
            request_id,
            getattr(request.user, "id", "-"),
            thread_id_raw,
        )
        if not thread_id_raw:
            raise APIError(msg="thread_id_required", code=40031, status_code=400)

        try:
            thread_uuid = uuid.UUID(thread_id_raw)
        except ValueError as exc:
            raise APIError(msg="invalid_thread_id", code=40032, status_code=400) from exc

        thread = ChatThread.objects.filter(id=thread_uuid, user=request.user, is_deleted=False).first()
        if thread is None:
            raise APIError(msg="thread_not_found", code=40401, status_code=404)

        max_dt = ChatMessage.objects.filter(user=request.user, thread_id=thread_uuid).aggregate(m=Max("server_updated_at"))["m"]

        logger.info(
            "chat thread-head success request_id=%s user_id=%s thread_id=%s last_server_updated_at=%s",
            request_id,
            request.user.id,
            str(thread.id),
            max_dt.isoformat() if max_dt is not None else None,
        )
        return success_response(
            {
                "thread_id": str(thread.id),
                "last_server_updated_at": max_dt.isoformat() if max_dt is not None else None,
            },
            msg="ok",
            code=0,
        )


class ChatSyncThreadPushView(APIView):
    """客户端上送会话级元数据：模型参数、图片送达方式、成员档案绑定等。"""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        request_id = request.headers.get("X-Request-ID", "-")
        serializer = ChatThreadPushRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        threads_payload = serializer.validated_data["threads"]
        result = [_to_thread_payload(t) for t in push_threads(request.user, threads_payload)]
        logger.info(
            "chat thread-push success request_id=%s user_id=%s accepted=%s",
            request_id,
            request.user.id,
            len(result),
        )
        return success_response({"threads": result}, msg="ok", code=0)


class ChatSyncThreadPullView(APIView):
    """按线程维度拉增量，用于最小带宽同步会话列表与软删除状态。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        request_id = request.headers.get("X-Request-ID", "-")
        cursor = request.query_params.get("cursor")
        limit = _normalize_limit(request.query_params.get("limit"), default=100, max_value=200)
        logger.info(
            "chat thread-pull start request_id=%s user_id=%s cursor=%s limit=%s",
            request_id,
            getattr(request.user, "id", "-"),
            cursor,
            limit,
        )

        queryset = ChatThread.objects.filter(user=request.user)
        page, meta = read_page(queryset, request.query_params, limit, owner=request.user.pk, scope="threads")
        return success_response({**meta, "threads": [_to_thread_payload(t) for t in page]}, msg="ok", code=0)


class ChatSyncThreadDeleteView(APIView):
    """客户端删除线程后上送服务端：线程采用软删除。"""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        request_id = request.headers.get("X-Request-ID", "-")
        serializer = ChatThreadDeleteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        requested_ids = serializer.validated_data["thread_ids"]
        deleted = delete_threads(request.user, requested_ids)
        logger.info(
            "chat thread-delete success request_id=%s user_id=%s requested=%s accepted=%s",
            request_id, request.user.id, len(requested_ids), len(deleted),
        )
        return success_response({"thread_ids": deleted}, msg="ok", code=0)


class ChatSyncClearView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChatClearRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tid = serializer.validated_data["thread_id"]
        cutoff, count = clear_messages(request.user, tid, serializer.validated_data["through"])
        return success_response({
            "thread_id": str(tid), "through": cutoff.isoformat(), "cleared_count": count,
        }, msg="ok", code=0)


class ChatSyncPullView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        request_id = request.headers.get("X-Request-ID", "-")
        cursor = request.query_params.get("cursor")
        limit = _normalize_limit(request.query_params.get("limit"), default=200, max_value=200)
        thread_id_raw = request.query_params.get("thread_id")
        logger.info(
            "chat pull start request_id=%s user_id=%s cursor=%s limit=%s thread_id=%s",
            request_id,
            getattr(request.user, "id", "-"),
            cursor,
            limit,
            thread_id_raw,
        )

        # Never load the full JSON request snapshot for a timeline projection.
        summaries = ChatRun.objects.select_related("usage").only(
            "assistant_message_id", "status", "started_at", "finished_at",
            "usage__model", "usage__prompt_tokens", "usage__completion_tokens",
            "usage__reasoning_tokens", "usage__model_calls", "usage__tool_calls",
        )
        queryset = ChatMessage.objects.filter(user=request.user, thread__is_deleted=False).prefetch_related(
            "blocks", Prefetch("ai_assistant_runs", queryset=summaries),
        )

        compact = history_requested(request.query_params) or request.query_params.get("compact") == "1"
        if thread_id_raw:
            try:
                thread_uuid = uuid.UUID(thread_id_raw)
            except ValueError as exc:
                raise APIError(msg="invalid_thread_id", code=40032, status_code=400) from exc
            thread = ChatThread.objects.only("cleared_through").filter(
                id=thread_uuid, user=request.user, is_deleted=False,
            ).first()
            if thread is None:
                raise APIError(msg="thread_not_found", code=40401, status_code=404)
            queryset = queryset.filter(thread_id=thread_uuid)
            if compact and thread.cleared_through:
                queryset = queryset.filter(created_at__gt=thread.cleared_through)
        elif compact:
            queryset = queryset.filter(
                Q(thread__cleared_through__isnull=True) | Q(created_at__gt=F("thread__cleared_through"))
            )

        scope = str(thread_uuid) if thread_id_raw else "all"
        page, meta = read_page(queryset, request.query_params, limit, owner=request.user.pk, scope=scope)
        return success_response({**meta, "messages": _message_payloads(request.user, page)}, msg="ok", code=0)


def _normalize_limit(raw: str | None, default: int, max_value: int) -> int:
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except Exception:
        return default
    return max(1, min(max_value, value))
