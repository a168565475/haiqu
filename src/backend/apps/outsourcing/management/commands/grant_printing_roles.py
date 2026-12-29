"""厂长、外协也能开丝印外发单（用户 2026-12-29 定：“都开”）。

丝印原来只有跟单能开，而且只能开本人跟的单。厂长、外协不跟单，要给整个模块的范围。默认只看不改，加 --apply 才改；别的权限不动。
"""
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from rest_framework.exceptions import APIException

from apps.access_control.models import RoleActionGrant
from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.access_control.services import add_module_grant, require_manager
from apps.core.api.concurrency import etag_for_instance
from apps.organizations.models import Employee, RoleProfile

ROLES = ("FACTORY_MANAGER", "OUTSOURCING")


class Command(BaseCommand):
    help = "给厂长、外协两个岗位加上“裁片丝印 · 办理外发”，范围是整个模块；默认只看不改。"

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
            raise CommandError("厂长、外协两个岗位没有找全。")
        app, codename = CUT_PIECE_PRINTING.split(".")
        has = dict(RoleActionGrant.objects.filter(role__in=roles, permission__content_type__app_label=app, permission__codename=codename).values_list("role_id", "scope"))
        for role in roles:
            self.stdout.write(f"{role.display_name}：{f'已经有了（{has[role.pk]}）' if role.pk in has else '要加，范围是整个模块'}")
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
                add_module_grant(request, role.pk, CUT_PIECE_PRINTING)
        except APIException as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("已加上")
