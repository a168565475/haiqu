"""把慢请求和出错的请求各记一行。只写位置、耗时和语句模板，不写参数、报错原文等业务内容。"""
import json
import logging
import re
import sys
import traceback
from pathlib import Path
from time import perf_counter

from django.conf import settings
from django.core.signals import got_request_exception
from django.db import connection
from django.dispatch import receiver

logger = logging.getLogger("erp.requests")
SLOW_SECONDS = 1.0
SELECT_COLUMNS = re.compile(r"^SELECT .+? FROM ")


def remember_error(request, exc):
    if request is not None:
        getattr(request, "_request", request)._logged_error = exc


@receiver(got_request_exception, dispatch_uid="erp_request_log")
def _remember_unhandled(request=None, **kwargs):
    remember_error(request, sys.exc_info()[1])


def _error_fields(exc):
    root = Path(settings.BASE_DIR)
    frames = [f"{Path(frame.filename).relative_to(root)}:{frame.lineno} {frame.name}"
              for frame in traceback.extract_tb(exc.__traceback__)
              if Path(frame.filename).is_relative_to(root) and frame.filename != __file__]
    fields = {"error": type(exc).__name__, "at": frames[-6:]}
    # 数据库报错的原文带整行数据，只取规则名和表名。
    cause = exc.__cause__
    diag = getattr(cause, "diag", None)
    for name, value in (("sqlstate", getattr(cause, "sqlstate", None)),
                        ("constraint", getattr(diag, "constraint_name", None)), ("table", getattr(diag, "table_name", None))):
        if value:
            fields[name] = value
    return fields


class RequestLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        count, seconds, slowest, slowest_sql = 0, 0.0, 0.0, ""

        def measure(execute, sql, params, many, context):
            nonlocal count, seconds, slowest, slowest_sql
            start = perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                spent = perf_counter() - start
                count += 1
                seconds += spent
                if spent > slowest:
                    slowest, slowest_sql = spent, sql

        start = perf_counter()
        with connection.execute_wrapper(measure):
            response = self.get_response(request)
        spent = perf_counter() - start
        failed = response.status_code >= 500
        if not failed and spent < SLOW_SECONDS:
            return response
        match = request.resolver_match
        entry = {
            "kind": "error" if failed else "slow", "method": request.method, "route": match.route if match else "",
            "pk": str(match.kwargs.get("pk", "")) if match else "", "status": response.status_code,
            "ms": round(spent * 1000), "queries": count, "db_ms": round(seconds * 1000),
            "slowest_ms": round(slowest * 1000),
            "slowest_sql": SELECT_COLUMNS.sub("SELECT … FROM ", " ".join(str(slowest_sql).split()))[:400],
            "request_id": getattr(request, "request_id", ""),
        }
        error = getattr(request, "_logged_error", None)
        if failed and error is not None:
            entry.update(_error_fields(error))
        logger.warning("%s", json.dumps(entry, ensure_ascii=False))
        return response
