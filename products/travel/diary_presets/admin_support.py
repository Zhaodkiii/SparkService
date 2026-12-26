from shared.permissions import PresetAdmin as PresetAdmin
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException
from .models import Template
from . import storage

class Conflict(APIException):
    status_code = 409
    default_detail = '内容已修改，请刷新后重试'

def lock_template(pk, data):
    obj = get_object_or_404(Template.objects.select_for_update(), pk=pk, audience='public',deleted_at__isnull=True)
    if data.get('revision') != obj.revision:
        raise Conflict()
    return obj

def preview(key):
    return storage.sign(key) if key else None
