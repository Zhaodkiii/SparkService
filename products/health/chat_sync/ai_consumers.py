from __future__ import annotations

import uuid

from django.conf import settings
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from chat_sync.ai_services.run_service import RunService


class ChatRunConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return
        self.groups = set()
        self.cursors = {}
        await self.accept()
        claims = self.scope.get("auth_claims") or {}
        self.session_group = None
        if claims.get("session_class") == "web" and claims.get("web_session_id"):
            from chat_sync.events import ChatSyncNotifier

            self.session_group = ChatSyncNotifier.web_session_group(str(claims["web_session_id"]))
            await self.channel_layer.group_add(self.session_group, self.channel_name)
        await self.send_json({"type": "chat.run.connected"})

    async def disconnect(self, code):
        for group in self.groups:
            await self.channel_layer.group_discard(group, self.channel_name)
        if getattr(self, "session_group", None):
            await self.channel_layer.group_discard(self.session_group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            await self.send_json({"type": "run.error", "code": "chat_ws_message_invalid"})
            return
        kind = content.get("type")
        if kind == "ping":
            await self.send_json({"type": "pong"})
            return
        if kind != "run.subscribe":
            await self.send_json({"type": "run.error", "code": "chat_ws_message_unsupported"})
            return
        run_id = content.get("run_id")
        try:
            run_id = str(uuid.UUID(str(run_id)))
            after = max(0, int(content.get("after_sequence") or 0))
        except (TypeError, ValueError, AttributeError, OverflowError):
            await self.send_json({"type": "run.error", "code": "chat_ws_subscription_invalid"})
            return
        run = await self._get_run(run_id)
        if run is None:
            await self.send_json({"type": "run.error", "code": "chat_run_not_found"})
            return
        group = f"chat_run_{run.id.hex}"
        max_subscriptions = max(1, int(getattr(settings, "CHAT_AI_WS_MAX_SUBSCRIPTIONS", 4)))
        if group not in self.groups and len(self.groups) >= max_subscriptions:
            await self.send_json({"type": "run.error", "code": "chat_ws_subscription_limit"})
            return
        await self.channel_layer.group_add(group, self.channel_name)
        self.groups.add(group)
        # A commit may have happened between authorization and group_add.
        # Channels serializes handlers, so queued live duplicates can be
        # discarded once replay reaches this fresh post-join watermark.
        run = await self._get_run(run_id)
        if run is None:
            await self._leave(run_id)
            await self.send_json({"type": "run.error", "code": "chat_run_not_found"})
            return
        self.cursors[run_id] = min(after, run.last_sequence)
        if not await self._catch_up(run_id, run.last_sequence):
            return
        await self.send_json({"type": "run.subscribed", "run_id": run_id,
                              "resume_after_sequence": self.cursors[run_id]})
        if run.is_terminal:
            await self._leave(run_id)

    async def _leave(self, run_id):
        group = f"chat_run_{uuid.UUID(run_id).hex}"
        self.cursors.pop(run_id, None)
        self.groups.discard(group)
        await self.channel_layer.group_discard(group, self.channel_name)

    async def _catch_up(self, run_id, target):
        while self.cursors[run_id] < target:
            cursor = self.cursors[run_id]
            events = await self._get_events(run_id, cursor)
            for event in events:
                if event["sequence"] != self.cursors[run_id] + 1:
                    break
                await self.send_json(event)
                self.cursors[run_id] = event["sequence"]
                if self.cursors[run_id] == target:
                    return True
            if self.cursors[run_id] == cursor:
                await self._leave(run_id)
                await self.send_json({"type": "run.error", "run_id": run_id,
                                      "code": "chat_ws_replay_incomplete", "resume_after_sequence": cursor})
                return False
        return True

    async def chat_run_event(self, event):
        payload = event.get("event") or {}
        run_id = payload.get("run_id")
        cursor = self.cursors.get(run_id)
        sequence = payload.get("sequence")
        if cursor is None or not isinstance(sequence, int) or sequence <= cursor:
            return
        if sequence > cursor + 1 and not await self._catch_up(run_id, sequence - 1):
            return
        await self.send_json(payload)
        self.cursors[run_id] = sequence
        if payload.get("type") == "run.done":
            await self._leave(run_id)

    async def chat_web_session_invalidated(self, event):
        await self.send_json({
            "type": "auth.session.invalidated",
            "msg": event.get("reason") or "web_session_revoked",
        })
        await self.close(code=4401)

    @database_sync_to_async
    def _get_run(self, run_id):
        try:
            return RunService.get_run(user_id=self.scope["user"].id, run_id=run_id)
        except Exception:
            return None

    @database_sync_to_async
    def _get_events(self, run_id, after):
        try:
            events = RunService.list_events(user_id=self.scope["user"].id, run_id=run_id, after_sequence=after, limit=200)
            return [RunService.serialize_event(event) for event in events]
        except Exception:
            return []
