"""Resolve mobile context once, then enforce product access on verified JWTs."""

import json

from django.conf import settings
from django.http import JsonResponse


CONTEXT_PATHS = tuple(
    "/api/v1/" + name + "/"
    for name in ("auth", "accounts", "otp", "device", "deactivation", "version")
)


def allowed_bundles():
    return set(settings.ACCOUNT_IDENTITY_SCOPE_ALIASES) | set(
        settings.ADDITIONAL_CLIENT_BUNDLES
    )


class BundleContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if path.startswith("/api/v1/"):
            values = [
                request.headers.get("X-Bundle-ID"),
                *request.GET.getlist("bundle_id"),
            ]
            if path.startswith(CONTEXT_PATHS) and request.method in (
                "POST",
                "PATCH",
                "DELETE",
                "PUT",
            ):
                if request.content_type == "application/json":
                    try:
                        data = json.loads(request.body or b"{}")
                    except (ValueError, UnicodeError):
                        data = None  # Let DRF report malformed JSON.
                    if isinstance(data, dict):
                        values.append(data.get("bundle_id"))
                else:
                    values.extend(request.POST.getlist("bundle_id"))
            supplied = {
                str(v).strip() for v in values if v is not None and str(v).strip()
            }
            if len(supplied) > 1 or not supplied.issubset(allowed_bundles()):
                return JsonResponse(
                    {
                        "code": 40081,
                        "msg": "bundle_id_conflict_or_unknown",
                        "data": None,
                    },
                    status=400,
                )
            request.client_bundle = next(iter(supplied), "")
        return self.get_response(request)
