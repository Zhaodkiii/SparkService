"""Control plane only: signing and HEAD. Never proxy resource bodies."""
import json
from infrastructure.storage.oss import bucket
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


from infrastructure.storage.diary import prefix as prefix, sign as sign_resource


def sign(key):
    return sign_resource(key,bucket)


def credentials(key):
    from aliyunsdkcore.client import AcsClient
    from aliyunsdksts.request.v20150401.AssumeRoleRequest import AssumeRoleRequest
    role = getattr(settings, 'DIARY_PRESETS_UPLOAD_ROLE_ARN', '')
    if not role:
        raise ImproperlyConfigured('DIARY_PRESETS_UPLOAD_ROLE_ARN is required; static credentials are never returned')
    request = AssumeRoleRequest()
    request.set_RoleArn(role)
    request.set_RoleSessionName('diary-preset-upload')
    request.set_DurationSeconds(3600)
    request.set_Policy(json.dumps({'Version': '1', 'Statement': [{
        'Effect': 'Allow', 'Action': ['oss:PutObject', 'oss:AbortMultipartUpload', 'oss:ListParts'],
        'Resource': [f'acs:oss:*:*:{settings.ALIYUN_OSS_BUCKET}/{key}']
    }]}))
    response = json.loads(AcsClient(settings.ALIYUN_ACCESS_KEY_ID,
                                   settings.ALIYUN_ACCESS_KEY_SECRET,
                                   settings.ALIYUN_OSS_REGION).do_action_with_exception(request))['Credentials']
    return dict(accessKeyId=response['AccessKeyId'], accessKeySecret=response['AccessKeySecret'],
                stsToken=response['SecurityToken'], expiration=response['Expiration'],
                bucket=settings.ALIYUN_OSS_BUCKET, region='oss-' + settings.ALIYUN_OSS_REGION,
                endpoint=settings.ALIYUN_OSS_ENDPOINT, key=key)
