"""外协能在手机上登记拉货：在丝印厂拉走多少、送到哪张车缝单（用户 2026-12-29 定）。

只给外协一个岗位，范围是整个模块；只管“从丝印厂拉走送车缝”，别的发料不放行。默认只看不改，加 --apply 才改；别的权限不动。
"""
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from rest_framework.exceptions import APIException

from apps.access_control.models import RoleActionGrant
from apps.access_control.module_operations import PICKUP_PRINTED_PIECES
from apps.access_control.services import add_module_grant, require_manager
from apps.core.api.concurrency import etag_for_instance
from apps.organizations.models import Employee, RoleProfile

ROLES = ("OUTSOURCING",)


class Command(BaseCommand):
    help = "给外协岗位加上“裁片丝印 · 登记拉货”，范围是整个模块；默认只看不改。"
    permission = PICKUP_PRINTED_PIECES

    def add_arguments(self, parser):
        parser.add_argument("--database-name", required=True, help="连的库叫什么，对不上就不做")
        parser.add_argument("--actor", default="", help="以哪位管理员的名义改，写员工编号；审计里记的是这位")
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        if connection.settings_dict["NAME"] != options["database_name"]:
            raise CommandError("连的不是这个库。")
        roles = list(RoleProfile.objects.filter(role_code__in=ROLES, archived_at=None).order_by("role_code"))
        if len(roles) != len(ROLES):
            raise CommandError("没有找到外协这个岗位。")
        app, codename = self.permission.split(".")
        has = set(RoleActionGrant.objects.filter(role__in=roles, permission__content_type__app_label=app, permission__codename=codename).values_list("role_id", flat=True))
        for role in roles:
            self.stdout.write(f"{role.display_name}：{'已经有了' if role.pk in has else '要加，范围是整个模块'}")
        if not options["apply"]:
            self.stdout.write("只看没改")
            return
        actor = Employee.objects.select_related("user").filter(employee_code=options["actor"]).first()
        if actor is None or actor.user is None:
            raise CommandError("--actor 要写一位管理员的员工编号。")
        request = SimpleNamespace(user=actor.user, META={}, headers={})
        try:
            require_manager(request)
            for role in roles:
                request.headers = {"If-Match": etag_for_instance(role)}
                add_module_grant(request, role.pk, self.permission)
        except APIException as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("已加上")
