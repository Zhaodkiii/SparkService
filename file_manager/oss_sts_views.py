import logging

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from common.response import error_response, success_response
from .legacy_upload import legacy_credentials
from file_manager.sts_utils import get_sts_credentials

logger = logging.getLogger(__name__)


def _sts_payload(user):
    from .scope import attachment_prefix
    return get_sts_credentials(object_prefix=attachment_prefix(user))


class STSCredentialsAPIView(APIView):
    """GET /api/v1/oss/sts/credentials/ — 通用 OSS STS（与 Health 路径语义对齐）。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            data = legacy_credentials(request) or _sts_payload(request.user)
            logger.info("OSS STS 签发成功 user_id=%s", request.user.id)
            return success_response(data, msg="success", code=0, status_code=status.HTTP_200_OK)
        except ValueError as e:
            logger.error("OSS STS 配置错误: %s", e)
            return error_response(
                msg=str(e),
                code=5001,
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        except RuntimeError as e:
            logger.error("OSS STS 失败: %s", e)
            return error_response(
                msg=str(e),
                code=5002,
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class OCRSTSCredentialsAPIView(APIView):
    """GET /api/v1/oss/ocr/sts/credentials/ — SparkClient OCR 已约定路径；仅授权 OCR 操作。"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            data = get_sts_credentials(role_arn=settings.ALIYUN_OCR_STS_ROLE_ARN,
                                       object_prefix="", ocr_only=True)
            logger.info("OCR STS 签发成功 user_id=%s", request.user.id)
            return success_response(data, msg="success", code=0, status_code=status.HTTP_200_OK)
        except ValueError as e:
            logger.error("OCR STS 配置错误: %s", e)
            return error_response(
                msg=str(e),
                code=5001,
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        except RuntimeError as e:
            logger.error("OCR STS 失败: %s", e)
            return error_response(
                msg=str(e),
                code=5002,
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
