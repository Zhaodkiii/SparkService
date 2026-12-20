"""Compatibility with 1.9.4 chat, which constructs bucket.host/objectKey itself."""
from django.conf import settings
from django.core import signing
from django.http import HttpResponse, HttpResponseRedirect
from django.views.decorators.http import require_safe

from .models import ManagedFile
from .url_utils import managed_file_download_url

SALT = 'file_manager.spark_chat_download.v1'
TTL = 600


def _private_chat_files():
    return ManagedFile.objects.filter(
        is_deleted=False, user__is_active=True, object_key__startswith='SparkClient/users/',
        business_relations__business_type='chat_attachment',
    ).distinct()


def chat_object_key(record):
    # Bind the short-lived URL to this exact object, not just its numeric ID.
    ticket = signing.dumps([record.pk, str(record.file_uuid), record.user_id], salt=SALT)
    return f'SparkClient/chat/{ticket}'


@require_safe
def chat_download(request, ticket):
    if settings.SECRET_KEY.startswith("django-insecure-") or len(ticket) > 256:
        return HttpResponse(status=404)
    try:
        pk, uid, owner = signing.loads(ticket, salt=SALT, max_age=TTL)
    except (signing.BadSignature, ValueError, TypeError):
        return HttpResponse(status=404)
    record = _private_chat_files().filter(pk=pk, file_uuid=uid, user_id=owner).first()
    url = managed_file_download_url(record) if record else ''
    if not url:
        return HttpResponse(status=404)
    response = HttpResponseRedirect(url)
    response['Cache-Control'] = 'private, no-store'
    response['Referrer-Policy'] = 'no-referrer'
    return response


def refresh_chat_downloads(user, messages):
    """Project fresh URLs only on authorized sync reads. Never persist credentials."""
    by_id = {}
    for message in messages:
        items = message.get('attachments')
        if message.get('tombstone') or not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            value = item.get('file_id', item.get('fileId'))
            if type(value) is int and 0 < value < 2**63:
                by_id.setdefault(value, []).append(item)
    if not by_id:
        return
    for record in _private_chat_files().filter(user=user, pk__in=by_id):
        url = managed_file_download_url(record)
        if url:
            for item in by_id[record.pk]:
                item['url'] = url
