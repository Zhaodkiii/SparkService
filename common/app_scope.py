"""Resolve mobile context once, then enforce product access on verified JWTs."""
import json

from django.conf import settings
from django.http import JsonResponse
from rest_framework.exceptions import PermissionDenied

from accounts.auth.authentication import SparkJWTAuthentication
from accounts.services.identity_scope_service import IdentityScopeService as Scope

TRAVEL = ('ai-production','ai-runtime','billing','experience','diary-presets','diary-customizations',
          'materials','fonts','print','regions','support')
ADMIN_TRAVEL = ('ai-production','ai-runtime','experience','diary-presets','diary-customizations',
                'print','support','content-sync')
ADMIN_SHARED = ('auth','users','devices','deactivations','dashboard','notification-center',
                'notifications','applications','channel-settings')
SHARED = ('auth','accounts','device','otp','deactivation','files','oss','version')
CONTEXT_PATHS = tuple('/api/v1/'+name+'/' for name in ('auth','accounts','otp','device','deactivation','version'))


def allowed_bundles():
    return set(settings.ACCOUNT_IDENTITY_SCOPE_ALIASES) | set(settings.ADDITIONAL_CLIENT_BUNDLES)


class BundleContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if path.startswith('/api/v1/'):
            values = [request.headers.get('X-Bundle-ID'), *request.GET.getlist('bundle_id')]
            if path.startswith(CONTEXT_PATHS) and request.method in ('POST','PATCH','DELETE','PUT'):
                if request.content_type == 'application/json':
                    try:
                        data = json.loads(request.body or b'{}')
                    except (ValueError, UnicodeError):
                        data = None  # Let DRF report malformed JSON.
                    if isinstance(data, dict):
                        values.append(data.get('bundle_id'))
                else:
                    values.extend(request.POST.getlist('bundle_id'))
            supplied = {str(v).strip() for v in values if v is not None and str(v).strip()}
            if len(supplied) > 1 or not supplied.issubset(allowed_bundles()):
                return JsonResponse({'code':40081,'msg':'bundle_id_conflict_or_unknown','data':None}, status=400)
            request.client_bundle = next(iter(supplied), '')
        return self.get_response(request)


def check_product(path, user, claims, declared=''):
    from backoffice.scope import can_manage_travel, can_manage_health

    bundle = claims.get('bundle_id') or ''
    if claims.get('session_class') == 'web' or claims.get('web_session_id'):
        bundle = 'cn.Zhaodk.Health.web'
    if (bundle and bundle not in allowed_bundles()) or (declared and bundle and declared != bundle):
        raise PermissionDenied('bundle_id_mismatch')
    admin = path.startswith('/api/admin/v1/')
    prefix = '/api/admin/v1/' if admin else '/api/v1/'
    area = path.removeprefix(prefix).split('/', 1)[0]
    if admin or '/manage/' in path or path == '/api/v1/materials/available/':
        if admin and area in ADMIN_SHARED:
            return  # Scoped by the shared administration view.
        check = can_manage_travel if area in (ADMIN_TRAVEL if admin else TRAVEL) else can_manage_health
        if not check(user):
            raise PermissionDenied('admin_scope_denied')
        return
    if not path.startswith('/api/v1/'):
        return
    scope = Scope.scope_for_user(user)
    if (bundle or declared) and Scope.resolve(bundle or declared) != scope:
        raise PermissionDenied('account_scope_mismatch')
    travel = scope == Scope.TRAVEL
    if travel and (bundle != Scope.TRAVEL or not claims.get('device_session_id')):
        raise PermissionDenied('travel_session_required')
    if area not in SHARED and (area in TRAVEL) != travel:
        raise PermissionDenied('app_scope_denied')


class ScopedJWTAuthentication(SparkJWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result:
            user, token = result
            check_product(request.path_info, user, token, getattr(request,'client_bundle',''))
        return result
