"""仅缓存员工本次的工作簿取证及计划输入。回读依据与保存回执随事务持久化。"""
from uuid import uuid4

from django.core.cache import caches
from rest_framework.exceptions import NotFound


TTL = 3600


def store(employee, kind, data, *, handle=None):
    handle = handle or uuid4().hex
    key = f"{employee.pk}:{kind}:{handle}"
    caches["bom_import"].set(key, data, TTL)
    return handle


def retrieve(employee, kind, handle):
    entry = caches["bom_import"].get(f"{employee.pk}:{kind}:{handle}")
    if entry is None:
        raise NotFound("当前员工没有该编号，或临时资料已过期。请重新读取本次工作簿。")
    return entry
