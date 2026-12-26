"""Stable imports for existing URL patterns and clients."""
import subprocess  # noqa: F401

from .ai_views import AdminAIModelCatalogDetailView as AdminAIModelCatalogDetailView
from .ai_views import AdminAIModelCatalogListView as AdminAIModelCatalogListView
from .ai_views import AdminAIProviderKeyDetailView as AdminAIProviderKeyDetailView
from .ai_views import AdminAIProviderKeyListView as AdminAIProviderKeyListView
from .ai_views import (
    AdminAIScenarioBindingDetailView as AdminAIScenarioBindingDetailView,
)
from .ai_views import (
    AdminAIScenarioBindingListCreateView as AdminAIScenarioBindingListCreateView,
)
from .ai_views import AdminAIScenarioSummaryListView as AdminAIScenarioSummaryListView
from .ai_views import AdminAIServerToolOptionsView as AdminAIServerToolOptionsView
from .ai_views import AdminAIToolOptionsView as AdminAIToolOptionsView
from .ai_views import AdminAITrialActionView as AdminAITrialActionView
from .ai_views import AdminAITrialDetailView as AdminAITrialDetailView
from .ai_views import AdminAITrialListView as AdminAITrialListView
from .ai_views import AdminSmallTaskDetailView as AdminSmallTaskDetailView
from .ai_views import AdminSmallTaskListCreateView as AdminSmallTaskListCreateView
from .operator_views import (
    AdminDeactivationAuditListView as AdminDeactivationAuditListView,
)
from .operator_views import AdminDeactivationCancelView as AdminDeactivationCancelView
from .operator_views import AdminDeactivationListView as AdminDeactivationListView
from .operator_views import AdminDeactivationRetryView as AdminDeactivationRetryView
from .operator_views import AdminDeviceListView as AdminDeviceListView
from .operator_views import AdminDeviceRevokeView as AdminDeviceRevokeView
from .operator_views import AdminUserDetailView as AdminUserDetailView
from .operator_views import AdminUserListView as AdminUserListView
from .operator_views import AdminUserProGrantView as AdminUserProGrantView
from .operator_views import AdminUserProRecycleView as AdminUserProRecycleView
from .operator_views import AdminUserStatusView as AdminUserStatusView
from .role_views import AdminAuditLogListView as AdminAuditLogListView
from .role_views import AdminPermissionListCreateView as AdminPermissionListCreateView
from .role_views import AdminRoleDetailView as AdminRoleDetailView
from .role_views import AdminRoleListCreateView as AdminRoleListCreateView
from .role_views import AdminRolePermissionAssignView as AdminRolePermissionAssignView
from .role_views import AdminUserRoleAssignView as AdminUserRoleAssignView
from .role_views import RoleAdministrationPermission as RoleAdministrationPermission
from .session_views import AdminAccessToken as AdminAccessToken
from .session_views import AdminAuthLoginView as AdminAuthLoginView
from .session_views import AdminAuthProfileView as AdminAuthProfileView
from .session_views import AdminDashboardOverviewView as AdminDashboardOverviewView
from .session_views import AdminLoginSerializer as AdminLoginSerializer
from .session_views import AdminRefreshToken as AdminRefreshToken
from .session_views import issue_admin_login_tokens as issue_admin_login_tokens
from .task_views import CELERY_MANAGED_TASKS as CELERY_MANAGED_TASKS
from .task_views import CHAT_AI_REQUIRED_TASKS as CHAT_AI_REQUIRED_TASKS
from .task_views import AdminAsyncTaskDashboardView as AdminAsyncTaskDashboardView
from .task_views import (
    AdminAsyncTaskManagerControlView as AdminAsyncTaskManagerControlView,
)
from .task_views import (
    AdminAsyncTaskManagerStatusView as AdminAsyncTaskManagerStatusView,
)
from .task_views import (
    _celery_registered_tasks_status as _celery_registered_tasks_status,
)
from .task_views import _celery_worker_queue_names as _celery_worker_queue_names
from .task_views import _get_celery_runtime_status as _get_celery_runtime_status
from .version_views import (
    AdminAppVersionConfigDetailView as AdminAppVersionConfigDetailView,
)
from .version_views import (
    AdminAppVersionConfigListCreateView as AdminAppVersionConfigListCreateView,
)
from .version_views import AdminVersionCheckLogListView as AdminVersionCheckLogListView
