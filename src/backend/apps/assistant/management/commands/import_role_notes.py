"""把起草好的岗位说明一次导进去。默认只看不写，加 --apply 才写；可以重复跑，同一岗位已有的同一句会跳过。

走 ``role_notes.save``，所以内容检查、每个岗位最多 30 条、操作记录都和页面上新建的一样。
正式站还没有这个命令时，可以把这个文件从标准输入喂给后端容器里的 python，用法一样，见 docs/assistant/deploy.md。
"""
import os
import sys
from collections import Counter

if __name__ == "__main__":  # 从标准输入跑时，要先把 Django 启动起来
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import APIException

NOTES = {
    "厂长": (
        "问“今天怎么样”时，先说已经超期和今天到期的单，再说有交期风险的单，最后说今天的产量。",
        "说一张单卡在哪里，要说清卡在哪道工序、还差多少。",
        "问人的情况，先说没到岗和没报工的，再说各车间做了多少。",
        "说交期风险时，按交期从早到晚排，每张单只说一句最要紧的原因。",
        "说安排出去的工作，先说过了截止时间还没交的，再说还没接单的。",
    ),
    "采购": (
        "说“报一下”某张单时，只说还没下单的料，和下了单的到齐没有。",
        "说没到的货，按约定到货日从早到晚排，超期的排最前，并写超了几天。",
        "说还要买什么，按最迟要买的日子从早到晚排，过了日子的排最前。",
        "问哪家供应商拖货，按供应商分开说，每家还有几样没到、其中几样超期。",
    ),
    "跟单": (
        "问一张单的进度，先说能不能按交期交，再说做到哪道工序、还差多少。",
        "一次问好几张单时，按交期从早到晚排，超期的排最前。",
        "单子有外发的，要说外发回来没有、还差多少。",
        "单子缺料的，要说缺哪种料、今天明天有没有料到。",
    ),
    "外协": (
        "外发单按约定回货日从早到晚说，超期的排最前，并写超了几天。",
        "说一张外发单，要说清发了多少、回了多少、还差多少。",
        "问该催哪家，按加工厂分开说，每家列出没回齐的外发单和超期天数。",
    ),
    "技术": (
        "问一张单用什么料，按 BOM 里的分区顺序说，每种料说规格、每件用量和总用量。",
        "说管材要把规格说全，不要省略。",
        "只给材料名问哪些单在用，按单号分开说，每张单说总共要用多少。",
    ),
    "车间": (
        "问今天做什么，先说已经超期和今天到期的，再说各道工序还差多少。",
        "说进度按工序先后说，每道工序说应做、已做、还差多少。",
        "说缺料，要说清是哪张单、缺哪种料、还差多少，今天明天有没有料到。",
        "问人，先说没到岗和没报工的。",
    ),
    "仓库": (
        "说库存先说总数，再分库区说，每个库区单独一行。",
        "管材有米数的，根数和米数都说。",
        "说半成品，要说清是哪个部位、做到哪一步、多少、放在哪。",
    ),
}


def live_notes(role):
    """这个岗位现在生效的说明。"""
    from apps.assistant.models import RoleNote, RoleNoteKind, RoleNoteStatus

    return RoleNote.objects.filter(kind=RoleNoteKind.NOTE, status=RoleNoteStatus.APPROVED).filter(Q(everyone=True) | Q(roles=role)).distinct()


def missing_roles(text: str, roles: list) -> list:
    """还没有这一句的岗位。停用过、没通过的也算有：是管理员定的，不能又给开回来。"""
    from apps.assistant.models import RoleNote, RoleNoteKind

    same = RoleNote.objects.filter(kind=RoleNoteKind.NOTE, text=text)
    if same.filter(everyone=True).exists():
        return []
    have = set(same.values_list("roles", flat=True))
    return [role for role in roles if role.pk not in have]


class Command(BaseCommand):
    help = "导入七个岗位的说明。先用 --list-roles 看岗位，再预览，最后加 --apply。"

    def add_arguments(self, parser):
        parser.add_argument("--list-roles", action="store_true", help="只列出现有岗位和人数，不做别的")
        parser.add_argument("--map", action="append", default=[], metavar="叫法=岗位代码[,岗位代码]", help="例如 车间=METAL_DIRECTOR,SEWING_DIRECTOR。没写的叫法不导")
        parser.add_argument("--by", default="", help="记在谁名下：员工编号。要有管理企业智能体的权限")
        parser.add_argument("--apply", action="store_true", help="真的写进去")

    def handle(self, *args, **options):
        if options["list_roles"]:
            return self._list_roles()
        mapping = self._mapping(options["map"])
        rows = [(name, text, roles, missing_roles(text, roles)) for name, roles in mapping.items() for text in NOTES[name]]
        self._show(mapping, rows)
        if not options["apply"]:
            self.stdout.write("只是预览，什么都没写。")
            return None
        author = self._author(options["by"])
        return self._write(mapping, rows, author)

    def _list_roles(self):
        from apps.access_control.selectors import current_assignments
        from apps.organizations.models import Employee, RoleProfile

        people = Counter()
        for employee in Employee.objects.filter(status="ACTIVE", archived_at__isnull=True):
            people.update(set(current_assignments(employee).values_list("role_profile_id", flat=True)))
        for role in RoleProfile.objects.filter(archived_at__isnull=True).order_by("role_code"):
            self.stdout.write(f"{role.role_code}\t{role.display_name}\t{people[role.pk]} 人\t已有说明 {live_notes(role).count()} 条")

    def _mapping(self, values) -> dict[str, list]:
        from apps.organizations.models import RoleProfile

        mapping, used = {}, {}
        for value in values:
            name, _, codes = value.partition("=")
            codes = [code.strip() for code in codes.split(",") if code.strip()]
            if name not in NOTES or not codes or name in mapping:
                raise CommandError(f"“{value}”写得不对。叫法只能是：{'、'.join(NOTES)}，每个写一次。")
            roles = {role.role_code: role for role in RoleProfile.objects.filter(role_code__in=codes, archived_at__isnull=True)}
            wrong = [code for code in codes if code not in roles]
            if wrong:
                raise CommandError(f"没有这些岗位，或者已经停用：{'、'.join(wrong)}")
            for code in codes:
                if used.setdefault(code, name) != name:
                    raise CommandError(f"{code} 同时对到了“{used[code]}”和“{name}”。")
            mapping[name] = [roles[code] for code in codes]
        if not mapping:
            raise CommandError("请用 --map 写明每个叫法对到哪个岗位。")
        return mapping

    def _author(self, code: str):
        from apps.access_control.module_policy import has_permission
        from apps.assistant.actor import ActorDenied, actor_for
        from apps.assistant.permissions import MANAGE
        from apps.organizations.models import Employee

        employee = Employee.objects.filter(employee_code=code).first() if code else None
        if employee is None:
            raise CommandError("请用 --by 写明记在谁名下（员工编号）。")
        try:
            allowed = has_permission(actor_for(employee.pk), MANAGE)
        except ActorDenied as exc:
            raise CommandError(str(exc)) from None
        if not allowed:
            raise CommandError("这个人没有管理企业智能体的权限。")
        return employee

    def _show(self, mapping, rows):
        for name, roles in mapping.items():
            mine = [row for row in rows if row[0] == name]
            new = sum(bool(row[3]) for row in mine)
            self.stdout.write(f"\n{name} → {'、'.join(f'{role.display_name}（{role.role_code}）' for role in roles)}：新建 {new} 条，跳过 {len(mine) - new} 条")
            for _, text, _, missing in mine:
                part = f"（只补给 {'、'.join(role.display_name for role in missing)}）" if missing and len(missing) < len(roles) else ""
                self.stdout.write(f"  {'＋' if missing else '－ 已有'} {text}{part}")
        left = [name for name in NOTES if name not in mapping]
        self.stdout.write(f"\n合计：新建 {sum(bool(row[3]) for row in rows)} 条，跳过 {sum(not row[3] for row in rows)} 条"
                          + (f"；没写对应、这次不导：{'、'.join(left)}" if left else ""))

    def _write(self, mapping, rows, author):
        from apps.assistant import role_notes
        from apps.assistant.models import RoleNoteKind

        made = 0
        try:
            with transaction.atomic():  # 有一条不行就全部不写
                for name, text, _, missing in rows:
                    if missing:
                        role_notes.save(kind=RoleNoteKind.NOTE, text=text, role_ids=[role.pk for role in missing], employee=author)
                        made += 1
        except APIException as exc:
            raise CommandError(f"没有写进去，一条都没留：{exc.detail}") from None
        self.stdout.write(f"\n已写入 {made} 条，记在 {author.display_name} 名下。现在生效的：")
        for name, roles in mapping.items():
            for role in roles:
                self.stdout.write(f"  {role.display_name}：{live_notes(role).count()} 条")


if __name__ == "__main__":
    Command(stdout=sys.stdout, stderr=sys.stderr).run_from_argv(["manage.py", "import_role_notes", *sys.argv[1:]])
