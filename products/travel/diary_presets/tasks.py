from shared.permissions import has_business_permission
from celery import shared_task
from .models import PresetSyncTask
from .sync_protocol import SyncError, wire_environment
from . import sync_engine
from .sync_transport import remote

from infrastructure.messaging.sync_worker import ACTIVE, execute, recover


def enqueue(pk, countdown=0):
    try:run_sync_task.apply_async(args=[str(pk)],countdown=countdown)
    except Exception:
        # Durable task remains queued; beat recovery will redeliver it.
        pass


def source_step(t,token):
    if t.state=='preflighting':
        if not t.remote_preflight_id:
            capabilities=remote('GET','capabilities/')
            if capabilities.get('environment')!='production' or capabilities.get('storage')!=wire_environment():raise SyncError('OSS_ENV_MISMATCH','来源和生产 OSS 配置不一致')
            result=remote('POST','preflights/',{'snapshot':t.snapshot,'storage':wire_environment(),'request_key':t.idempotency_key})
            t.remote_preflight_id=result['id'];t.save(update_fields=['remote_preflight_id','updated_at'])
        result=remote('GET','preflights/'+t.remote_preflight_id+'/')
        t.result=result.get('result',{});t.baseline=t.result.get('target_fingerprint','')
        if result['state']=='ready':
            from django.utils.dateparse import parse_datetime
            t.state='ready';t.expires_at=parse_datetime(result['expires_at'])
        elif result['state'] in ('failed','conflict','expired'):t.state=result['state']
        t.save();return t.state=='preflighting'
    if not t.remote_id:
        # Query by deterministic business key first, including after any lost POST response.
        existing=remote('GET','imports/by-key/'+t.idempotency_key+'/')
        if existing.get('found'):
            t.remote_id=existing['id']
        else:
            if not t.actor or not t.actor.is_active or not has_business_permission(t.actor, 'diary_presets.sync_template') or not has_business_permission(t.actor, 'diary_presets.change_template'):
                raise SyncError('PERMISSION_REVOKED','同步权限已撤销，请由授权管理员重新预检')
            from .models import Template
            from .sync_protocol import snapshot_for
            if snapshot_for(Template.objects.get(pk=t.library_uuid)) != t.snapshot:
                raise SyncError('SOURCE_CHANGED','来源在确认后已变化，请重新预检')
            result=remote('POST','imports/',{'preflight_id':t.remote_preflight_id,'idempotency_key':t.idempotency_key,'content_hash':t.content_hash,'target_fingerprint':t.baseline})
            t.remote_id=result['id']
        t.save(update_fields=['remote_id','updated_at'])
    result=remote('GET','imports/'+t.remote_id+'/')
    t.result=result['result'];t.commit_status=result['commit_status'];t.state=result['state'];t.save()
    return t.state in ACTIVE


@shared_task(ignore_result=True)
def run_sync_task(pk):
    return execute(pk, model=PresetSyncTask, kind="template", engine=sync_engine,
                   source_step=source_step, enqueue=enqueue)


@shared_task(ignore_result=True)
def recover_sync_tasks():
    recover(PresetSyncTask, enqueue)
