"""看别人的待办：谁能看谁的、他说的是哪一位。

超级管理员看谁的都行。厂长看能派工作给他们的那些人（``factory_access.assignees``）：各车间的人，加上仓管、采购、外协、品质这些
生产协作的岗位，业务那边的不在内。别人只能看自己的。
"""
import re
from collections import defaultdict
from dataclasses import dataclass

from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import Employee, EmployeeRoleAssignment
from apps.workflow.factory_access import assignees, is_manager

MOST = 4  # 一个岗位最多一次查几位，再多先问是哪位
SELF = frozenset(("自己", "我", "本人", "我自己", "他自己"))
_TAIL = re.compile("(那边|那里|那儿|这边|部门|部|岗位|岗|同事|人员|他们|们|的)$")
_ASKING = "(那边|那里|那儿|那头|这边|手上|手头|他|她|们|今天|现在|最近|目前|都|还){0,3}(有|要|该|剩)(什么|啥|哪些|哪几|几件|几个|多少|没)"


@dataclass(frozen=True)
class Asked:
    """``people`` 是能查的几位；查不了的写明原因 ``note``，要让他挑的放在 ``choices``。"""

    people: tuple = ()
    note: str = ""
    choices: tuple[str, ...] = ()


def _working():
    return Employee.objects.filter(status="ACTIVE", archived_at=None, user__is_active=True)


def reach(actor):
    """他能看谁的待办，不含他自己。"""
    if actor.user.is_superuser:
        return _working()
    return assignees(actor) if is_manager(actor) else Employee.objects.none()


def roles_of(people) -> dict:
    """员工 → 现在的岗位名称。"""
    now, found = timezone.now(), defaultdict(list)
    rows = EmployeeRoleAssignment.objects.filter(employee__in=people, role_profile__archived_at=None, effective_from__lte=now).filter(
        Q(effective_to=None) | Q(effective_to__gt=now)).order_by("role_profile__display_name")
    for employee, name in rows.values_list("employee_id", "role_profile__display_name"):
        if name not in found[employee]:
            found[employee].append(name)
    return found


def called(people, roles) -> str:
    """“仓管 甲、乙”：岗位一样的只写一次。"""
    found = defaultdict(list)
    for person in people:
        found["、".join(roles.get(person.pk, ()))].append(person.display_name)
    return "；".join(f"{role} {'、'.join(names)}".strip() for role, names in found.items())


def mentioned(actor) -> str:
    """他这一句点名问的是哪位、哪个岗位有什么要办的；没点名的给空。模型漏填 who 时靠它拦住。"""
    said = actor.said.words[-1] if actor.said and actor.said.words else ""
    if not said:
        return ""
    roles = roles_of(_working())
    own = {actor.employee.display_name, *roles.get(actor.employee.pk, ())}
    names = {*_working().values_list("display_name", flat=True), *(name for row in roles.values() for name in row)} - own
    return next((name for name in sorted(names, key=len, reverse=True) if len(name) >= 2 and re.search(re.escape(name) + _ASKING, said)), "")


def find(actor, who: str) -> Asked:
    allowed = reach(actor).order_by("employee_code", "pk")
    if not actor.user.is_superuser and not is_manager(actor):
        return Asked(note="他只能查自己的待办，查不了别人的。照实说，不能拿他自己的待办当成别人的来答。")
    word = who.strip()
    while (short := _TAIL.sub("", word)) and short != word:
        word = short
    # 厂长问“厂长有什么要办的”，就是他自己
    people = {person.pk: person for person in (*allowed, *_working().filter(pk=actor.employee.pk))}
    roles = roles_of(people)
    everyone = sorted({name for row in roles.values() for name in row})
    picked = [person for person in people.values() if person.display_name == who.strip()]
    for same in (lambda name: name == word, lambda name: word in name or name in word):
        picked = picked or [person for person in people.values() if any(same(name) for name in roles.get(person.pk, ()))]
    if not picked:
        limit = "" if actor.user.is_superuser else "他是厂长，只能查生产这边、能派工作的人，业务那边的查不了。"
        return Asked(note=f"没有对上“{who}”。{limit}choices 是他能查的岗位：意思对得上哪个就用哪个再查一次（例如仓库就是仓管），都对不上就照实说查不了，不能拿他自己的待办来答。",
                     choices=tuple(everyone))
    if len(picked) > MOST:
        return Asked(note=f"“{who}”有 {len(picked)} 位，先问他是哪一位，再用名字查。", choices=tuple(person.display_name for person in picked))
    return Asked(people=tuple(picked))
