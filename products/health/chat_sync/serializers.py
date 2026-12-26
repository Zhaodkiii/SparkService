from rest_framework import serializers

from chat_sync.models import ChatMessage, ChatThread
from chat_sync.contracts import BlockContractError, decode_block


class ChatRemoteThreadSerializer(serializers.Serializer):
    thread_id = serializers.UUIDField()
    title = serializers.CharField(allow_blank=True)
    scenario = serializers.ChoiceField(choices=ChatThread.Scenario.choices)
    patient_id = serializers.UUIDField(required=False, allow_null=True)
    member_id = serializers.IntegerField(required=False, allow_null=True)
    is_deleted = serializers.BooleanField(required=False, default=False)
    deleted_at = serializers.DateTimeField(required=False, allow_null=True)
    updated_at = serializers.DateTimeField(required=False)
    server_updated_at = serializers.DateTimeField(required=False)
    image_delivery_mode = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    icon_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    icon_color_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    is_pinned = serializers.BooleanField(required=False, default=False)
    pinned_at = serializers.DateTimeField(required=False, allow_null=True)
    current_model_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    temperature = serializers.FloatField(required=False, allow_null=True)
    top_p = serializers.FloatField(required=False, allow_null=True)
    max_tokens = serializers.IntegerField(required=False, allow_null=True)
    max_messages = serializers.IntegerField(required=False, allow_null=True)
    role_prompt = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    system_prompt = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class ChatRemoteMessageSerializer(serializers.Serializer):
    thread_id = serializers.UUIDField()
    role = serializers.ChoiceField(choices=ChatMessage.Role.choices)
    model_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    client_message_id = serializers.UUIDField()
    server_message_id = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    delivery_state = serializers.ChoiceField(choices=ChatMessage.DeliveryState.choices)
    created_at = serializers.DateTimeField()
    server_updated_at = serializers.DateTimeField(required=False, allow_null=True)
    tombstone = serializers.BooleanField(required=False, default=False)
    thread_current_model_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    thread_temperature = serializers.FloatField(required=False, allow_null=True)
    thread_top_p = serializers.FloatField(required=False, allow_null=True)
    thread_max_tokens = serializers.IntegerField(required=False, allow_null=True)
    thread_max_messages = serializers.IntegerField(required=False, allow_null=True)
    thread_role_prompt = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    thread_system_prompt = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    attachments = serializers.JSONField(required=False)
    blocks = serializers.ListField(child=serializers.JSONField(), required=True)
    reasoning_content = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    reasoning_duration_ms = serializers.IntegerField(required=False, allow_null=True)
    reasoning_expanded = serializers.BooleanField(required=False)
    reasoning_visibility = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate_blocks(self, value):
        for index, block in enumerate(value):
            try:
                decode_block(block or {}, block_index=index)
            except BlockContractError as exc:
                raise serializers.ValidationError({"index": index, "code": exc.code}) from exc
        return value


class ChatRemoteMessageBlockUpdateSerializer(serializers.Serializer):
    thread_id = serializers.UUIDField()
    client_message_id = serializers.UUIDField()
    block = serializers.JSONField()

    def validate_block(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("invalid_block")
        serializers.UUIDField().run_validation(value.get("id"))
        try:
            decode_block(value or {})
        except BlockContractError as exc:
            raise serializers.ValidationError({"code": exc.code}) from exc
        return value


class ChatPushRequestSerializer(serializers.Serializer):
    messages = ChatRemoteMessageSerializer(many=True, required=False, default=list)
    block_updates = ChatRemoteMessageBlockUpdateSerializer(many=True, required=False, default=list)


class ChatThreadPushRequestSerializer(serializers.Serializer):
    threads = ChatRemoteThreadSerializer(many=True)


class ChatThreadDeleteRequestSerializer(serializers.Serializer):
    thread_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)


class ChatClearRequestSerializer(serializers.Serializer):
    thread_id = serializers.UUIDField()
    through = serializers.DateTimeField()
