"""Sign new private attachments while preserving legacy public URLs."""

from urllib.parse import quote, urlsplit

import oss2

from django.conf import settings

from .sts_utils import _endpoint_url


def attachment_bucket():
    endpoint = _endpoint_url(settings.ALIYUN_OSS_REGION)
    host = urlsplit(endpoint if "://" in endpoint else "//" + endpoint).hostname
    bucket = settings.ALIYUN_OSS_BUCKET
    if not all((host, bucket, settings.ALIYUN_ACCESS_KEY_ID, settings.ALIYUN_ACCESS_KEY_SECRET)):
        return None
    auth = oss2.Auth(settings.ALIYUN_ACCESS_KEY_ID, settings.ALIYUN_ACCESS_KEY_SECRET)
    return oss2.Bucket(auth, "https://" + host.removeprefix(bucket + "."), bucket)


def managed_file_download_url(file_record) -> str:
    object_key = (getattr(file_record, "object_key", None) or "").strip()
    for root in ("SparkClient/users/", "traveldiary/attachments/users/"):
        if object_key.startswith(root):
            prefix = f"{root}{file_record.user_id}/"
            if (not object_key.startswith(prefix) or "\\" in object_key
                    or any(part in ("", ".", "..") for part in object_key.split("/"))):
                return ""
            storage = attachment_bucket()
            if not storage:
                return ""
            return storage.sign_url("GET", object_key, 600, slash_safe=True)

    fp = (getattr(file_record, "file_path", None) or "").strip()
    if fp.startswith("http://") or fp.startswith("https://"):
        return fp

    if not object_key:
        return ""

    endpoint = _endpoint_url(settings.ALIYUN_OSS_REGION)
    bucket = (getattr(settings, "ALIYUN_OSS_BUCKET", None) or "").strip()
    if not endpoint or not bucket:
        return ""

    normalized = endpoint if endpoint.startswith("http") else f"https://{endpoint}"
    if normalized.endswith("/"):
        normalized = normalized[:-1]
    if bucket not in normalized:
        normalized = normalized.replace("://", f"://{bucket}.", 1)
    key = quote(object_key.lstrip("/"), safe="/")
    return f"{normalized}/{key}"
