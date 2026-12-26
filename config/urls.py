"""
URL configuration for SparkService project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from font_library.urls import admin_urlpatterns as fonts_admin_urls
from billing.urls import admin_urlpatterns as billing_admin_urls
from material_library.urls import admin_urlpatterns as materials_admin_urls
from django.conf import settings
from django.http import JsonResponse
from django.urls import include, path
from django.conf.urls.static import static
from accounts.auth.views import TokenObtainUnifiedView, TokenRefreshView


def health_check(_request):
    return JsonResponse({"status": "ok", "service": "SparkService 哈哈哈请求成功更新成功啦"})


from diary_customizations.processor import Processor as CustomizationProcessor
from diary_customizations.resource_processor import Processor as ResourceProcessor
from ai_runtime.urls import admin_urlpatterns as ai_runtime_admin_urls
from file_manager.legacy_upload import legacy_put
from file_manager.chat_links import chat_download

urlpatterns = [
    path("SparkClient/chat/<str:ticket>", chat_download, name="legacy-chat-download"),
    path("SparkClient/<path:key>", legacy_put, name="legacy-oss-put"),
    path("api/v1/experience/", include("public_experience.app_urls")),
    path("api/admin/v1/experience/", include("public_experience.admin_urls")),
    path("api/admin/v1/content-sync/", include("backoffice.content_sync_urls")),
    path("api/v1/preset-sync/", include("diary_presets.sync_urls")),
    path("api/v1/font-sync/", include("font_library.sync_urls")),
    path("api/admin/v1/fonts/", include(fonts_admin_urls)),
    path("api/v1/fonts/", include("font_library.urls")),
    path("api/public/v1/", include("public_experience.urls")),
    path("api/admin/v1/billing/", include(billing_admin_urls)),
    path("api/v1/billing/", include("billing.urls")),
    path("api/v1/regions/", include("regions.urls")),
    path("api/v1/support/", include("support_center.urls")),
    path("api/admin/v1/support/", include("support_center.admin_urls")),
    path("api/v1/diary-customizations/", include("diary_customizations.urls")),
    path("api/admin/v1/diary-customizations/", include("diary_customizations.admin_urls")),
    path("api/internal/diary-customizations/processor/", CustomizationProcessor.as_view()),
    path("api/v1/print/", include("print_orders.urls")),
    path("api/admin/v1/print/", include("print_orders.admin_urls")),
    path("api/v1/material-sync/", include("material_library.sync_urls")),
    path("api/admin/v1/materials/", include(materials_admin_urls)),
    path("api/v1/materials/", include("material_library.urls")),
    path("api/v1/diary-presets/", include("diary_presets.urls")),
    path("api/admin/v1/diary-presets/", include("diary_presets.admin_urls")),
    path("api/internal/diary-presets/processor/", ResourceProcessor.as_view()),
    path('api/v1/ai-runtime/', include('ai_runtime.urls')),
    path('api/admin/v1/ai-runtime/', include(ai_runtime_admin_urls)),
    path('api/v1/ai-production/', include('ai_production.urls')),
    path('health/', health_check, name='health_check'),
    path('admin/', admin.site.urls),
    path('api/v1/auth/token/', TokenObtainUnifiedView.as_view(), name='token_obtain_pair'),
    path('api/v1/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/v1/', include('accounts.urls')),
    path('api/v1/ai/', include('ai_config.urls')),
    path('api/v1/ai/chat/', include('chat_sync.urls')),
    path('api/v1/ai/knowledge/', include('chat_sync.ai_knowledge.urls')),
    path('api/v1/ai/memory/', include('chat_sync.ai_memory.urls')),
    path('api/v1/medical/', include('medical.urls')),
    path('api/v1/nutrition/', include('nutrition.urls')),
    path('api/v1/tasks/', include('task_system.urls')),
    path('api/v1/files/', include('file_manager.urls')),
    path('api/v1/oss/', include('file_manager.oss_urls')),
    path('api/v1/version/', include('app_version.urls')),
    path('api/v1/content/', include('content.urls')),
    path('api/v1/subscriptions/', include('subscriptions.urls')),
    path('api/v1/integrations/revenuecat/', include('subscriptions.webhook_urls')),
    path('api/admin/v1/', include('backoffice.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
