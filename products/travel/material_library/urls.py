from django.urls import include, path
from . import views
from . import catalog_v2 as catalog, management_api as admin
from . import sync_api as sync
from . import lifecycle_api as lifecycle
from . import user_stickers

admin_urlpatterns = [
    path("<uuid:template>/", views.Manage.as_view()),
    path("options/", admin.Options.as_view()),
    path(
        "active-categories/",
        views.Categories.as_view(permission_classes=[admin.MaterialAdminPermission]),
    ),
    path("templates/", admin.Templates.as_view()),
    path("libraries/", admin.Libraries.as_view()),
    path("libraries/<uuid:pk>/draft/", admin.Draft.as_view()),
    path("libraries/<uuid:pk>/validate/", admin.Validate.as_view()),
    path("libraries/<uuid:pk>/publish/", admin.Publish.as_view()),
    path("libraries/<uuid:pk>/availability/", admin.Availability.as_view()),
    path("libraries/<uuid:pk>/placement/", admin.Placement.as_view()),
    path("libraries/<uuid:pk>/versions/", admin.Versions.as_view()),
    path("libraries/<uuid:pk>/restore-draft/", admin.Restore.as_view()),
    path("materials/", admin.Materials.as_view()),
    path("materials/<uuid:pk>/revisions/", admin.Revisions.as_view()),
    path("materials/<uuid:pk>/usage/", admin.MaterialUsage.as_view()),
    path("materials/<uuid:pk>/availability/", admin.MaterialAvailability.as_view()),
    path("uploads/", admin.Uploads.as_view()),
    path("uploads/<uuid:pk>/", admin.UploadDetail.as_view()),
    path("uploads/<uuid:pk>/complete/", admin.UploadComplete.as_view()),
    path("jobs/<uuid:pk>/", admin.UploadDetail.as_view()),
    path("categories/", admin.Dictionary.as_view(), {"target": "categories"}),
    path("tags/", admin.Dictionary.as_view(), {"target": "tags"}),
    path("audit-logs/", admin.Audit.as_view()),
    path("sync/options/", sync.SyncOptions.as_view()),
    path(
        "libraries/<uuid:pk>/production-sync/preflight/", sync.SourcePreflight.as_view()
    ),
    path("libraries/<uuid:pk>/sync-history/", sync.SourceHistory.as_view()),
    path("sync-tasks/<uuid:pk>/", sync.SourceTask.as_view()),
    path("sync-tasks/<uuid:pk>/confirm/", sync.SourceConfirm.as_view()),
    path("sync-tasks/<uuid:pk>/retry/", sync.SourceRetry.as_view()),
    path("templates/<uuid:template>/links/", lifecycle.TemplateLinks.as_view()),
    path("libraries/<uuid:pk>/links/", lifecycle.LibraryLinks.as_view()),
    path("libraries/<uuid:pk>/deletion-preview/", lifecycle.DeletionPreview.as_view()),
    path("libraries/<uuid:pk>/recycle/", lifecycle.Recycle.as_view()),
    path("cleanup/", lifecycle.CleanupScan.as_view()),
    path("cleanup/<uuid:pk>/execute/", lifecycle.CleanupExecute.as_view()),
]
admin_urlpatterns.append(path("available/", views.Available.as_view()))

urlpatterns = [
    path("available/", views.Available.as_view()),
    path("items/", views.Items.as_view()),
    path("categories/", views.Categories.as_view()),
    path("libraries/", views.Libraries.as_view()),
    path("libraries/<uuid:pk>/items/", views.Items.as_view()),
    path("<str:target>/<uuid:pk>/favorite/", views.Favorite.as_view()),
    path("revisions/<int:pk>/download/", views.Download.as_view()),
    path("libraries/<uuid:pk>/", catalog.LibraryDetail.as_view()),
    path("items/<uuid:pk>/", catalog.ItemDetail.as_view()),
    path("tags/", catalog.Tags.as_view()),
    path("stickers/draw/", catalog.StickerDraw.as_view()),
    path("stickers/draw", catalog.StickerDraw.as_view()),
    path("previews/resolve/", catalog.Previews.as_view()),
    path("personal/uploads/", user_stickers.Upload.as_view()),
    path("personal/stickers/", user_stickers.Stickers.as_view()),
    path("personal/stickers/<uuid:pk>/", user_stickers.StickerDetail.as_view()),
    path("personal/uploads", user_stickers.Upload.as_view()),
    path("personal/stickers", user_stickers.Stickers.as_view()),
    path("personal/stickers/<uuid:pk>", user_stickers.StickerDetail.as_view()),
    # Retain the original wire paths for existing clients.
    path("manage/", include(admin_urlpatterns)),
]
