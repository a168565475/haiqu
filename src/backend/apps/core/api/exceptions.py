from django.db import OperationalError
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    ErrorDetail,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.views import exception_handler

from ..request_log import remember_error


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "请求与当前数据状态冲突。"
    default_code = "conflict"


class DatabaseMigrationRequired(Conflict):
    api_error_code = "DATABASE_MIGRATION_REQUIRED"


class DatabaseBusy(APIException):
    """数据库操作超过网页进程的时间上限，已由数据库放弃。"""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "database_busy"
    api_error_code = "DATABASE_BUSY"
    messages = {
        "55P03": "数据正被其他操作占用，请稍后重试。",
        "57014": "处理时间过长，已自动停止，请缩小范围或稍后重试。",
    }


class BuyerAddressRequired(ValidationError):
    """销售订单确认时买方地址缺失或已经失效。"""

    api_error_code = "BUYER_ADDRESS_REQUIRED"
    error_meta = {"field": "buyer_address_id", "recovery_action": "EDIT_BUYER_ADDRESS"}

    def __init__(self, detail="确认销售订单前，请选择当前买方主体的有效地址。"):
        super().__init__({"buyer_address_id": [detail]}, code="buyer_address_required")


def _plain_value(value):
    if isinstance(value, dict):
        return {key: _plain_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_value(item) for item in value]
    if isinstance(value, ErrorDetail):
        return str(value)
    return value


def _first_message(value):
    if isinstance(value, dict):
        for item in value.values():
            message = _first_message(item)
            if message:
                return message
    elif isinstance(value, (list, tuple)):
        for item in value:
            message = _first_message(item)
            if message:
                return message
    elif value:
        return str(value)
    return "请求处理失败"


def _error_code(exc, response):
    custom_code = getattr(exc, "api_error_code", None)
    if custom_code:
        return custom_code
    if isinstance(exc, ValidationError):
        return "VALIDATION_ERROR"
    if isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
        return "AUTHENTICATION_REQUIRED"
    if isinstance(exc, PermissionDenied):
        return "PERMISSION_DENIED"
    if isinstance(exc, NotFound):
        return "NOT_FOUND"
    if isinstance(exc, Throttled):
        return "TOO_MANY_REQUESTS"
    if response.status_code == status.HTTP_409_CONFLICT:
        return "CONFLICT"
    if response.status_code == status.HTTP_412_PRECONDITION_FAILED:
        return "PRECONDITION_FAILED"
    if response.status_code == status.HTTP_428_PRECONDITION_REQUIRED:
        return "PRECONDITION_REQUIRED"
    return "REQUEST_FAILED"


def api_exception_handler(exc, context):
    request = context.get("request")
    busy = DatabaseBusy.messages.get(getattr(exc.__cause__, "sqlstate", None)) if isinstance(exc, OperationalError) else None
    if busy:
        remember_error(request, exc)
        exc = DatabaseBusy(busy)
    response = exception_handler(exc, context)

    if request is None or not request.path.startswith(("/api/v1/", "/api/assistant/v1/", "/mcp/factory")):
        return response
    if response is None:
        return None

    details = _plain_value(response.data)
    field_errors = details if isinstance(exc, ValidationError) and isinstance(details, dict) else {}
    error = {
        "code": _error_code(exc, response),
        "message": _first_message(details),
        "field_errors": field_errors,
        "request_id": getattr(request, "request_id", None),
    }
    error_meta = getattr(exc, "error_meta", None)
    if error_meta is not None:
        error["meta"] = _plain_value(error_meta)
    response.data = {"error": error}
    return response
