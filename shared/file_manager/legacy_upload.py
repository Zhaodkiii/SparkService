"""Narrow OSS V1 PUT adapter for SparkClient before object_prefix support.

The SDK treats custom DNS names as CNAMEs. No real cloud key leaves this
adapter. It signs a short-lived user ticket and derives a separate V1 secret.
"""
import base64
import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from uuid import UUID

import oss2
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.http import HttpResponse
from django.utils.crypto import salted_hmac
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from accounts.services.identity_scope_service import IdentityScopeService as Scope
from .scope import attachment_prefix
from .url_utils import attachment_bucket

TTL = 900
LIMIT = 64 * 1024 * 1024
BUCKET = 'spark-legacy'
SALT = 'file_manager.legacy_put.v1'


def _host(request):
    host = request.get_host().lower()
    configured = getattr(settings, 'LEGACY_SPARK_UPLOAD_HOST', '').lower()
    if configured:
        host = configured
    elif host != 'api.dreamwhale.top' and host not in settings.ALLOWED_HOSTS:
        return ''
    if (not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}', host)
            or host.endswith(('.aliyuncs.com', '.aliyuncs.com.cn'))):
        return ''
    return host


def _secret(ticket):
    return salted_hmac(SALT + '.secret', ticket, algorithm='sha256').hexdigest()


def legacy_credentials(request):
    if request.headers.get('X-Bundle-ID') or Scope.scope_for_user(request.user) != Scope.HEALTH:
        return None
    host = _host(request)
    if not host:
        return None
    if settings.SECRET_KEY.startswith('django-insecure-'):
        raise ValueError('Configure a private Django signing key for legacy uploads')
    kid = 'STS.' + secrets.token_hex(12)
    ticket = signing.dumps([request.user.pk, kid, host], salt=SALT)
    return dict(access_key_id=kid, access_key_secret=_secret(ticket), security_token=ticket,
                expiration=int(time.time()) + TTL, bucket_name=BUCKET,
                region=settings.ALIYUN_OSS_REGION, endpoint='https://' + host)


def _authenticate(request, key):
    ticket = request.headers.get('x-oss-security-token', '')
    if settings.SECRET_KEY.startswith('django-insecure-') or len(ticket) > 512 or request.META.get('QUERY_STRING'):
        return None
    try:
        uid, kid, host = signing.loads(ticket, salt=SALT, max_age=TTL)
        date = request.headers['Date']
        if (host != request.get_host().lower() or host != _host(request)
                or abs(time.time() - parsedate_to_datetime(date).timestamp()) > 300):
            return None
    except (signing.BadSignature, ValueError, KeyError, TypeError, OverflowError, OSError):
        return None
    # OSSModel.m signs decoded objectKey and sorted lowercase x-oss-* headers.
    headers = {k.lower(): v for k, v in request.headers.items() if k.lower().startswith('x-oss-')}
    canonical = ''.join(f'{k}:{headers[k]}\n' for k in sorted(headers))
    message = '\n'.join(['PUT', request.headers.get('Content-MD5', ''),
                         request.headers.get('Content-Type', ''), date,
                         f'{canonical}/{BUCKET}/SparkClient/{key}'])
    signature = base64.b64encode(hmac.digest(_secret(ticket).encode(), message.encode(), 'sha1')).decode()
    if not hmac.compare_digest(request.headers.get('Authorization', '').encode(),
                               f'OSS {kid}:{signature}'.encode()):
        return None
    user = get_user_model().objects.filter(pk=uid, is_active=True).first()
    return user if user and Scope.scope_for_user(user) == Scope.HEALTH else None


def _parts(key):
    if not re.fullmatch(r'[0-9]{8}/[a-fA-F0-9-]{36}/[^/\\\x00-\x1f]{1,255}', key):
        return None
    day, uid, name = key.split('/')
    try:
        datetime.strptime(day, '%Y%m%d')
        if str(UUID(uid)) != uid.lower() or name in ('.', '..'):
            return None
    except ValueError:
        return None
    return uid, name


@csrf_exempt
@require_http_methods(['PUT'])
def legacy_put(request, key):
    if not _parts(key):
        return HttpResponse(status=400)
    user = _authenticate(request, key)
    if not user:
        return HttpResponse(status=403)
    try:
        size = int(request.headers.get('Content-Length', '0'))
    except ValueError:
        return HttpResponse(status=400)
    if not 0 < size <= LIMIT:
        return HttpResponse(status=413)
    body = request.read(size)
    digest = hashlib.md5(body, usedforsecurity=False)
    md5 = base64.b64encode(digest.digest()).decode()
    if len(body) != size or request.headers.get('Content-MD5', md5) != md5:
        return HttpResponse(status=400)
    storage = attachment_bucket()
    if not storage:
        return HttpResponse(status=503)
    try:
        result = storage.put_object(attachment_prefix(user) + key, body, headers={
            'Content-Type': 'application/octet-stream', 'x-oss-forbid-overwrite': 'true',
            'x-oss-object-acl': 'private', 'Content-MD5': md5,
        })
    except oss2.exceptions.OssError as exc:
        return HttpResponse(status=409 if exc.status == 409 else 502)
    response = HttpResponse()
    response['ETag'] = '"' + digest.hexdigest().upper() + '"'
    response['x-oss-request-id'] = result.request_id
    if result.crc is not None:
        response['x-oss-hash-crc64ecma'] = str(result.crc)
    return response


def registered_key(request, data):
    """Validate a successful single PUT under the requesting owner's prefix."""
    original = data['object_key']
    if not original.startswith('SparkClient/') or Scope.scope_for_user(request.user) != Scope.HEALTH:
        return None
    key = original.removeprefix('SparkClient/')
    if _parts(key) != (data['file_uuid'], data['original_name']) or data['storage_type'] != 'oss':
        return None
    canonical = attachment_prefix(request.user) + key
    storage = attachment_bucket()
    if not storage:
        return None
    try:
        meta = storage.head_object(canonical)
    except oss2.exceptions.OssError as exc:
        if exc.status in (403, 404):
            return None
        raise
    if meta.content_length == data['file_size'] and meta.etag.lower() == data['file_md5']:
        return canonical
    return None
