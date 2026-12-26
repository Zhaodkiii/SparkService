"""Versioned JSON contract for admin clients, negotiated via Accept."""

from django.utils.cache import patch_vary_headers
from rest_framework.response import Response

PROFILE = "application/json; profile=spark-admin-v1"


class AdminContractMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_template_response(self, request, response):
        if not request.path_info.startswith("/api/admin/v1/") or not isinstance(
            response, Response
        ):
            return response
        patch_vary_headers(response, ("Accept",))
        if request.headers.get("Accept") != PROFILE or response.status_code in (
            204,
            304,
        ):
            return response
        if getattr(response, "is_admin_envelope", False):
            return response
        data = response.data
        if response.status_code >= 400:
            if (
                isinstance(data, dict)
                and isinstance(data.get("code"), int)
                and {"msg", "data"} <= data.keys()
            ):
                return response
            message = (
                (data.get("message") or data.get("detail") or data)
                if isinstance(data, dict)
                else data
            )
            response.data = {"code": -1, "msg": message or "请求失败", "data": data}
        elif 200 <= response.status_code < 300:
            response.data = {"code": 0, "msg": "success", "data": data}
        return response
