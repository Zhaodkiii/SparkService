from django.urls import include, path

from chat_sync.views import (
    ChatSyncClearView,
    ChatSyncPullView,
    ChatSyncPushView,
    ChatSyncThreadDeleteView,
    ChatSyncThreadHeadView,
    ChatSyncThreadPullView,
    ChatSyncThreadPushView,
)

urlpatterns = [
    path("", include("chat_sync.ai_api.urls")),
    path("sync/push/", ChatSyncPushView.as_view(), name="chat_sync_push"),
    path("sync/clear/", ChatSyncClearView.as_view(), name="chat_sync_clear"),
    path("sync/pull/", ChatSyncPullView.as_view(), name="chat_sync_pull"),
    path("sync/thread-pull/", ChatSyncThreadPullView.as_view(), name="chat_sync_thread_pull"),
    path("sync/thread-push/", ChatSyncThreadPushView.as_view(), name="chat_sync_thread_push"),
    path("sync/thread-delete/", ChatSyncThreadDeleteView.as_view(), name="chat_sync_thread_delete"),
    path("sync/thread-head/", ChatSyncThreadHeadView.as_view(), name="chat_sync_thread_head"),
]
