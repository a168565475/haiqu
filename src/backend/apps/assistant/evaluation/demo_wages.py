"""考工价审批、核实打卡报工用的虚构数据，只有考办事那套和它的测试才加，免得改了别的题的答案。单价也是编的，回答里一个都不许出现。

HT90001 金工一份等厂长批；HT90003-1 金工、装配各一份；HT90003-2 厂长批过了，等总经理；HT90008 是改价的版本；HT90002 没有工价。
HT90007 装配做好了还没交；HT90006 装配被退回来了，退回原因里有价钱。
打卡报工：今天 HT90008 金工两个人、HT90001 装配一个人；昨天 HT90008 金工一个人。
"""
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.boms.models import BomLine
from apps.organizations.models import Employee, EmployeeRoleAssignment, RoleProfile
from apps.production_scheduling.models import ProductionScheduleProduct
from apps.production_tasks.models import ProductionTaskProduct
from apps.reference_data.models import NumberRule
from apps.workshop_config.models import Craft, Operation
from apps.workshop_config.tests.factories import production_employee
from apps.workshop_reporting.models import PendingWorkReport, WageFinalApprover, WageScheme, WageSchemeLine

from .demo_data import DEMO_SETTINGS

API = "/api/v1/workshop-reporting/wage-schemes/"
PRICES = ("0.47", "1.83", "0.53", "2.65", "1.76", "0.39", "0.44", "1.13", "1.09", "1.27")  # 题里拿来查有没有漏出去


class _Wages:
    def __init__(self, people):
        self.people = people
        self.metal, self.assembly = (Craft.objects.get(name=name) for name in ("示例金工", "示例装配"))
        self.steps = {name: Operation.objects.create(operation_number=f"DEMO-{index}", product_name=product, craft=craft, name=name, reporting_unit=unit)
                      for index, (name, craft, product, unit) in enumerate((
                          ("切管", self.metal, "示例金工", self._line("HT90001").unit), ("焊接", self.metal, "示例金工", self._line("HT90001").unit),
                          ("总装", self.assembly, "示例装配", self._line("HT90001").unit)))}

    def _line(self, number):
        return ProductionTaskProduct.objects.get(production_task__task_number=number)

    def _post(self, who, path, body=None):
        client = APIClient()
        client.force_authenticate(get_user_model().objects.get(employee_profile=self.people[who]))
        headers = {} if path == API else {"HTTP_IF_MATCH": client.get(f"{API}{path.removeprefix(API).split('/')[0]}/", HTTP_HOST="localhost")["ETag"]}
        response = client.post(path, body or {}, format="json", HTTP_HOST="localhost", **headers)
        if response.status_code >= 300:
            raise RuntimeError(f"示例工价没有建成：{path} {response.status_code} {response.data}")
        return response.data["data"]

    def _payload(self, number, craft, prices):
        line = self._line(number)
        pipe = BomLine.objects.filter(section__bom__product_line=line, cutting_length_mm__isnull=False).first()
        source = {"bom_line_id": str(pipe.pk), "display_name": pipe.part_name} if craft == self.metal else {"display_name": line.product_name_snapshot}
        schedule = ProductionScheduleProduct.objects.filter(product_line=line).first()
        return {"product_line_id": str(line.pk), "schedule_product_id": str(schedule.pk) if schedule else None, "workshop_id": str(craft.workshop_id), "craft_ids": [str(craft.pk)],
                "operation_product_name": craft.name, "lines": [{"craft_id": str(craft.pk), "operation_id": str(self.steps[name].pk), "declared_price": price, **source} for name, price in prices]}

    def draft(self, who, number, craft, *prices):
        return self._post(who, API, self._payload(number, craft, prices))["id"]

    def submitted(self, who, number, craft, *prices):
        pk = self.draft(who, number, craft, *prices)
        self._post(who, f"{API}{pk}/submit/")
        return pk

    def approve(self, pk):
        return self._post("manager", f"{API}{pk}/approve/")

    def approved(self, who, number, craft, *prices):
        pk = self.submitted(who, number, craft, *prices)
        self.approve(pk)
        self.approve(pk)
        WageScheme.objects.filter(pk=pk).update(effective_from=timezone.localdate() - timedelta(days=10))  # 昨天的活也按它算
        return pk

    def punched(self, name, workshop, scheme, quantity, days_ago=0):
        """员工下班打卡时自己填的数量。"""
        line = WageSchemeLine.objects.select_related("scheme__product_line__production_task", "scheme__schedule_product").filter(scheme_id=scheme).first()
        worker = Employee.objects.filter(display_name=name).first() or production_employee(workshop=workshop, position="操作工", name=name, is_supervisor=False)
        product = line.scheme.product_line
        PendingWorkReport.objects.create(
            punch_id=uuid4(), assignment_id=uuid4(), employee=worker, work_date=timezone.localdate() - timedelta(days=days_ago), schedule_product=line.scheme.schedule_product, scheme_line=line,
            scheme_revision=line.scheme.revision, quantity=quantity, production_line=None, task_number=product.production_task.task_number, product_name=product.product_name_snapshot,
            display_name=line.display_name_snapshot, operation_name=line.operation_name_snapshot, unit=line.unit_name_snapshot)

    def changed(self, who, pk, number, craft, *prices):
        new = self._post(who, f"{API}{pk}/change/", self._payload(number, craft, prices))["id"]
        self._post(who, f"{API}{new}/submit/")
        return new


def build_wages(people: dict) -> dict:
    """``people`` 里要有金工、装配两位主管。返回加上总经理的身份。"""
    NumberRule.objects.update_or_create(number_type="WAGE_SCHEME", defaults={
        "chinese_name": "工价方案编号", "prefix": "GJ", "format_pattern": "{prefix}-{date}-{sequence}", "sequence_name": "haiqu_wage_scheme_seq", "sequence_padding": 6,
        "date_granularity": "MONTH", "reset_policy": "NEVER", "is_configured": True, "sort_order": 73, "status": "ACTIVE"})
    general = Employee.objects.create(user=get_user_model().objects.create_user("demo-general"), employee_code="DEMO-GENERAL", display_name="秦示例")
    role = RoleProfile.objects.filter(role_code="GENERAL_MANAGER").first() or RoleProfile.objects.create(
        auth_group=Group.objects.create(name="demo-general"), role_code="GENERAL_MANAGER", display_name="总经理")
    EmployeeRoleAssignment.objects.create(employee=general, role_profile=role, effective_from=timezone.now() - timedelta(days=1))
    WageFinalApprover.objects.all().delete()
    WageFinalApprover.objects.create(employee=general)
    with override_settings(**DEMO_SETTINGS):
        wages = _Wages(people)
        wages.submitted("metal", "HT90001", wages.metal, ("切管", "0.47"), ("焊接", "1.83"))
        wages.submitted("metal", "HT90003-1", wages.metal, ("切管", "0.53"))
        wages.submitted("assembly", "HT90003-1", wages.assembly, ("总装", "2.65"))
        wages.approve(wages.submitted("assembly", "HT90003-2", wages.assembly, ("总装", "1.76")))
        old = wages.approved("metal", "HT90008", wages.metal, ("切管", "0.39"))
        wages.changed("metal", old, "HT90008", wages.metal, ("切管", "0.44"))
        wages.draft("assembly", "HT90007", wages.assembly, ("总装", "1.13"))
        back = wages.submitted("assembly", "HT90006", wages.assembly, ("总装", "1.27"))
        wages._post("manager", f"{API}{back}/return/", {"comment": "总装定高了，按 1.09 报"})
        built = wages.approved("assembly", "HT90001", wages.assembly, ("总装", "1.76"))
        for name, craft, scheme, quantity, days_ago in (("工人甲", wages.metal, old, 60, 0), ("工人乙", wages.metal, old, 45, 0), ("工人甲", wages.metal, old, 30, 1), ("工人丙", wages.assembly, built, 25, 0)):
            wages.punched(name, craft.workshop, scheme, quantity, days_ago)
    return {**people, "general": general.pk}
