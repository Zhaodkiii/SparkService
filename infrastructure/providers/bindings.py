"""Resolve channel configuration without importing any account models."""

import os
import re
from django.conf import settings
from common import identity


def profile(bundle, channel):
    bindings = settings.APP_CHANNEL_BINDINGS.get(bundle, {})
    if not isinstance(bindings, dict):
        return {}
    alias = bindings.get(channel)
    if alias is None:
        # Existing Health installations retain their original channel credentials.
        if identity.resolve(bundle) == identity.TRAVEL:
            return {}
        return {"legacy": True}
    if not isinstance(alias, str) or not alias:
        return {}
    config = settings.CHANNEL_PROFILES.get(alias, {})
    if not isinstance(config, dict) or config.get("channel") != channel:
        return {}
    return {k: v for k, v in config.items() if k != "legacy"}


def sms_settings(bundle):
    cfg = profile(bundle, "sms")
    if cfg.get("legacy"):
        return dict(
            sign=settings.ALIYUN_SMS_SIGN_NAME,
            otp=settings.ALIYUN_SMS_OTP_TEMPLATE_CODE,
            notification=settings.ALIYUN_SMS_NOTIFICATION_TEMPLATE_CODE,
            banned=settings.ALIYUN_SMS_ACCOUNT_BANNED_TEMPLATE_CODE,
        )
    return cfg


def mail_settings(bundle):
    cfg = profile(bundle, "email")
    if cfg.get("legacy"):
        return dict(
            brand="DreamWhale",
            sender=settings.DEFAULT_FROM_EMAIL,
            support_url="https://dreamwhale.top",
        )
    return cfg


def apns_settings(bundle, environment=""):
    cfg = profile(bundle, "apns")
    if cfg.get("legacy"):
        cfg = {
            "environments": ["sandbox" if settings.APNS_USE_SANDBOX else "production"],
            "key_id": settings.APNS_KEY_ID,
            "team_id": settings.APNS_TEAM_ID,
            "key_path": settings.APNS_AUTH_KEY_PATH,
        }
    else:
        prefix = cfg.get("credential_prefix", "APNS")
        if not isinstance(prefix, str) or not re.fullmatch("[A-Z][A-Z0-9_]*", prefix):
            return {}
        cfg = {
            **cfg,
            "key_path": os.getenv(prefix + "_AUTH_KEY_PATH", ""),
            "team_id": os.getenv(prefix + "_TEAM_ID", ""),
            "key_id": os.getenv(prefix + "_KEY_ID", ""),
        }
    environments = cfg.get("environments", [])
    if not isinstance(environments, (list, tuple)):
        return {}
    env = (
        environment
        or cfg.get("default_environment")
        or (environments[0] if len(environments) == 1 else "")
    )
    # SparkClient 1.9.4 did not send push_environment. Preserve the old
    # server selection only within the environments allowed by its binding.
    if not env and identity.resolve(bundle) == identity.HEALTH:
        env = "sandbox" if settings.APNS_USE_SANDBOX else "production"
    if env not in ("sandbox", "production") or env not in environments:
        return {}
    return {**cfg, "environment": env}
