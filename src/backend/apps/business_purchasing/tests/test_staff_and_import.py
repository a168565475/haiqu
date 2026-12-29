import json
import tempfile
import zipfile
from io import StringIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import SimpleTestCase
from django.utils import timezone

from apps.business_purchasing.models import BizSupplier
from apps.business_purchasing.pinyin import search_pinyin
from apps.business_purchasing.staff import MIDDLE_ROLES
from apps.business_purchasing.supplier_import import short_name
from apps.organizations.models import EmployeeOrganizationAssignment, EmployeeRoleAssignment, OrganizationUnit, RoleProfile

from .support import ALL_ORDER, PNG, ROOT, SUPPLIER, BusinessPurchasingCase

HEADER = ["录入采购", "供应商名称", "地址", "联系人", "联系电话", "微信", "工厂面积", "擅长产品", "产品照片", "品质", "价格", "交期", "配合度", "备注"]


def workbook(path, rows, picture_row=None):
    """只写最少内容的 xlsx，和在线表格导出的一样不带规范的样式。"""
    body = "".join(
        f'<row r="{number}">' + "".join(f'<c r="{chr(65 + column)}{number}" t="inlineStr"><is><t>{escape(text)}</t></is></c>'
                                       for column, text in enumerate(row) if text) + "</row>"
        for number, row in enumerate(rows, 1))
    with zipfile.ZipFile(path, "w") as book:
        book.writestr("xl/worksheets/sheet1.xml",
                      f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{body}</sheetData></worksheet>')
        if picture_row:
            draw = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
            main, office = "http://schemas.openxmlformats.org/drawingml/2006/main", "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
            book.writestr("xl/drawings/drawing1.xml",
                          f'<d:wsDr xmlns:d="{draw}" xmlns:a="{main}" xmlns:r="{office}"><d:oneCellAnchor><d:from><d:row>{picture_row - 1}</d:row></d:from>'
                          f'<d:pic><a:blip r:embed="rId1"/></d:pic></d:oneCellAnchor></d:wsDr>')
            book.writestr("xl/drawings/_rels/drawing1.xml.rels", '<Relationships><Relationship Id="rId1" Target="media/image1.png"/></Relationships>')
            book.writestr("xl/drawings/media/image1.png", PNG)


class NameTests(SimpleTestCase):
    def test_short_name(self):
        for name, expected in (("永康市甲乙工贸有限公司", "甲乙"), ("武义县丙丁休闲用品厂", "丙丁"), ("浙江戊己户外用品有限责任公司", "戊己"), ("甲乙", "甲乙"), ("永康市工贸有限公司", "")):
            self.assertEqual(short_name(name), expected, name)

    def test_pinyin(self):
        self.assertEqual(search_pinyin("叁森 厂", "叁森"), "ssc sansenchang ss sansen")
        self.assertEqual(search_pinyin("", None), "")


class StaffTests(BusinessPurchasingCase):
    def place(self, client, code, department):
        now = timezone.now()
        group, _ = Group.objects.get_or_create(name=code)
        role, _ = RoleProfile.objects.get_or_create(role_code=code, defaults={"display_name": code, "auth_group": group})
        EmployeeRoleAssignment.objects.create(employee=client.employee, role_profile=role, effective_from=now)
        EmployeeOrganizationAssignment.objects.create(employee=client.employee, organization_unit=department, is_primary=True, effective_from=now)

    def test_only_business_department_people(self):
        business, _ = OrganizationUnit.objects.get_or_create(unit_code="DEPT_BUSINESS", defaults={"unit_name": "业务部"})
        other, _ = OrganizationUnit.objects.get_or_create(unit_code="DEPT_TEST_OTHER", defaults={"unit_name": "别的部门"})
        viewer = self.person("看的人", ALL_ORDER)
        for name, code, department in (("业务甲", "SALESPERSON", business), ("经理乙", "ACCOUNT_MANAGER", business), ("中台丙", MIDDLE_ROLES[0], business),
                                       ("别处丁", "SALESPERSON", other), ("财务戊", "FINANCE", business)):
            self.place(self.person(name), code, department)
        people = {row["name"]: (row["is_sales"], row["is_middle"]) for row in viewer.get(f"{ROOT}options/").data["data"]["employees"]}
        self.assertEqual(people, {"业务甲": (True, False), "经理乙": (True, False), "中台丙": (False, True)})


class ImportTests(BusinessPurchasingCase):
    def run_import(self, rows, names=None, **options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "名单.xlsx"
            workbook(path, [HEADER, *rows], options.pop("picture_row", None))
            if names:
                (Path(folder) / "names.json").write_text(json.dumps(names), encoding="utf-8")
                options["names"] = str(Path(folder) / "names.json")
            output = StringIO()
            call_command("import_biz_suppliers", file=str(path), stdout=output, **options)
            return output.getvalue()

    def test_import(self):
        recorder = self.person("采购甲", SUPPLIER)
        rows = [
            ["采购甲", "甲地一号工贸有限公司", "甲地", "张", "138", "", "8000", "椅", "", "★★★★☆", "★★★☆☆", "☆☆☆☆☆", "", "老供应商"],
            ["不在系统的人", "二号", "", "", "", "", "", "桌"],
            ["采购甲", " 甲地一号工贸有限公司 ", "", "李", "139", "", "500"],
            ["", "", "", "", "", "", "", "", "", "☆☆☆☆☆"],
        ]
        names = {"二号": {"full_name": "甲地二号家具厂", "short_name": "二号"}}
        self.assertIn("新增 2 家", self.run_import(rows, names))
        self.assertFalse(BizSupplier.objects.exists())
        self.run_import(rows, names, execute=True, picture_row=2)
        first = BizSupplier.objects.get(full_name="甲地一号工贸有限公司")
        self.assertEqual((first.quality, first.price, first.delivery, first.recorded_by, first.photos.count()), (4, 3, None, recorder.employee, 1))
        self.assertIn("李，139，面积 500", first.remark)
        second = BizSupplier.objects.get(full_name="甲地二号家具厂")
        self.assertEqual((second.recorded_by, second.recorded_by_name, second.short_name), (None, "不在系统的人", "二号"))
        first.phone = "改过"
        first.save()
        self.assertIn("新增 0 家，已经有的 2 家", self.run_import(rows, names, execute=True))
        self.assertEqual(BizSupplier.objects.get(pk=first.pk).phone, "改过")
        self.assertEqual(recorder.get(f"{ROOT}suppliers/", {"q": "EH"}).data["data"][0]["short_name"], "二号")
