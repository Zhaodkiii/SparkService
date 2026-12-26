from django.conf import settings


def prefix():
    return (
        getattr(settings, "DIARY_PRESETS_OSS_PREFIX", "traveldiary/presets/").strip("/")
        + "/"
    )


def private_prefix():
    return (
        getattr(
            settings, "CUSTOMIZATIONS_OSS_PREFIX", "traveldiary/customizations/"
        ).strip("/")
        + "/"
    )


def sign(key, bucket):
    if not key.startswith((prefix() + "blobs/", private_prefix())):
        raise ValueError("Invalid resource key")
    return bucket().sign_url("GET", key, 900, slash_safe=True)
