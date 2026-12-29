"""当前账号是什么岗位。和 /api/auth/me/ 的 effective_access.roles 是同一份。"""
from django.conf import settings

from apps.access_control import sales_policy


def _roles(request):
    return sales_policy.access_for(request)["roles"] if settings.ACCESS_MANAGEMENT_ENABLED else []


def role_codes(request) -> set[str]:
    return {role["code"] for role in _roles(request)}


def role_titles(request) -> list[str]:
    return [role["name"] for role in _roles(request)]
