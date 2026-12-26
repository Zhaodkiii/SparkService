"""Audit writes must not leak credentials or poison the caller's transaction."""

import logging
import re
from datetime import date, time
from decimal import Decimal
from uuid import UUID

from django.core.files import File
from django.db import transaction

from backoffice.models import AdminAuditLog

logger = logging.getLogger(__name__)
_SENSITIVE = {
    "password",
    "passphrase",
    "refresh",
    "access",
    "token",
    "key",
    "apikey",
    "authorization",
    "cookie",
    "setcookie",
    "secret",
    "privatekey",
    "secretkey",
    "accesskeyid",
    "accesskeysecret",
    "otp",
    "otpcode",
    "smscode",
    "emailcode",
    "verificationcode",
    "credential",
    "credentials",
    "signature",
    "sts",
    "idtoken",
    "authcode",
    "codeverifier",
    "sessionid",
    "signedurl",
}


def sanitize(data, depth=0):
    if depth > 20:
        return "[depth limit]"
    if isinstance(data, (date, time)):
        return data.isoformat()
    if isinstance(data, (Decimal, UUID)):
        return str(data)
    if isinstance(data, (File, bytes, bytearray)):
        return "[file]"
    if isinstance(data, dict):
        result = {}
        for key, value in data.items():
            normalized = re.sub("[^a-z0-9]", "", str(key).lower())
            sensitive = normalized in _SENSITIVE or normalized.endswith(
                ("password", "token", "secret", "apikey", "privatekey", "credential")
            )
            result[str(key)] = "***" if sensitive else sanitize(value, depth + 1)
        return result
    if isinstance(data, (list, tuple)):
        return [sanitize(item, depth + 1) for item in data]
    return data


def write_audit_log(
    request,
    *,
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    status_code: int = 200,
    response_payload=None,
):
    try:
        user = getattr(request, "user", None)
        body = getattr(request, "data", None)
        if hasattr(body, "getlist"):
            body = dict(body)
        address = (
            request.META.get("HTTP_X_FORWARDED_FOR")
            or request.META.get("REMOTE_ADDR")
            or ""
        )
        with transaction.atomic():
            AdminAuditLog.objects.create(
                user=user if user and user.is_authenticated else None,
                action=action[:128],
                resource_type=resource_type[:64],
                resource_id=str(resource_id)[:64],
                method=request.method[:16],
                path=request.path[:255],
                status_code=status_code,
                request_id=(getattr(request, "request_id", "") or "")[:64],
                ip_address=address.partition(",")[0].strip()[:64],
                user_agent=request.META.get("HTTP_USER_AGENT", "") or "",
                request_payload=sanitize(body),
                response_payload=sanitize(response_payload),
            )
    except Exception as exc:
        logger.error(
            "Audit write failed action=%s reason=%s", action, type(exc).__name__
        )
