from django.urls import include, path
from . import api
from .processor import Processor
from . import sync_api as sync

admin_urlpatterns = [
    path("options/", api.Options.as_view()),
    path("families/", api.Families.as_view()),
    path("families/<uuid:pk>/<str:action>/", api.FamilyAdmin.as_view()),
    path("uploads/", api.Uploads.as_view()),
    path("uploads/<uuid:pk>/complete/", api.UploadComplete.as_view()),
    path("sync/options/", sync.SyncOptions.as_view()),
    path(
        "families/<uuid:pk>/production-sync/preflight/", sync.SourcePreflight.as_view()
    ),
    path("families/<uuid:pk>/sync-history/", sync.SourceHistory.as_view()),
    path("sync-tasks/<uuid:pk>/", sync.SourceTask.as_view()),
    path("sync-tasks/<uuid:pk>/confirm/", sync.SourceConfirm.as_view()),
    path("sync-tasks/<uuid:pk>/retry/", sync.SourceRetry.as_view()),
]

urlpatterns = [
    path("families/", api.Catalog.as_view()),
    path("families/<uuid:pk>/", api.Catalog.as_view()),
    path("mine/", api.Personal.as_view()),
    path("families/<uuid:pk>/<str:action>/", api.Personal.as_view()),
    path("download-plans/", api.Download.as_view()),
    path("processor/", Processor.as_view()),
    # Retain the original wire paths for existing clients.
    path("manage/", include(admin_urlpatterns)),
]
