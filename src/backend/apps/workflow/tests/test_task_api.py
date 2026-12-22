from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.audit.models import AuditLog
from apps.crm.models import CustomerTimelineEvent
from apps.customers.models import CustomerAccount, CustomerAssignment, CustomerTaskLink, CustomerTransactionEntity
from apps.organizations.models import Employee, EmployeeOrganizationAssignment, OrganizationUnit
from apps.quotations.models import Quotation, QuotationVersion
from apps.samples.models import SampleItem, SampleRequest

from ..models import BusinessTask, TaskReminder


class TaskApiFixture(APITestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="task_api_user")
        self.employee = Employee.objects.create(
            user=self.user,
            employee_code="TASK_API_USER",
            display_name="任务接口测试员工",
        )
        self.other_user = user_model.objects.create_user(username="task_api_other")
        self.other_employee = Employee.objects.create(
            user=self.other_user,
            employee_code="TASK_API_OTHER",
            display_name="其他任务测试员工",
        )
        # 通用客户任务只允许指派或转交给当前业务部员工。
        department, _ = OrganizationUnit.objects.get_or_create(
            unit_code="DEPT_BUSINESS", defaults={"unit_name": "业务部"},
        )
        for employee in (self.employee, self.other_employee):
            EmployeeOrganizationAssignment.objects.create(
                employee=employee, organization_unit=department, is_primary=True, effective_from=timezone.now(),
            )
        self.user.user_permissions.set(
            Permission.objects.filter(content_type__app_label="workflow")
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.customer = self.create_customer("TASK_CUSTOMER", "任务客户", self.employee)
        self.other_customer = self.create_customer(
            "OTHER_TASK_CUSTOMER",
            "其他任务客户",
            self.other_employee,
        )

    def create_customer(self, code, name, owner):
        customer = CustomerAccount.objects.create(
            account_code=code,
            account_name=name,
            primary_country_code="CN",
        )
        CustomerAssignment.objects.create(
            customer_account=customer,
            employee=owner,
            assignment_role="PRIMARY_OWNER",
            effective_from=timezone.now(),
        )
        return customer


class TaskApiTests(TaskApiFixture):
    def test_create_customer_task_writes_link_audit_and_timeline(self):
        response = self.client.post(
            "/api/v1/tasks/",
            {
                "assignee_employee_id": str(self.employee.pk),
                "title": "跟进客户需求",
                "description": "电话确认规格",
                "priority": "HIGH",
                "source_type": "CUSTOMER",
                "source_id": str(self.customer.pk),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        task = BusinessTask.objects.get(pk=response.data["data"]["id"])
        self.assertTrue(
            CustomerTaskLink.objects.filter(
                customer_account=self.customer,
                business_task=task,
                is_primary_source=True,
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                object_type="BUSINESS_TASK",
                object_id=task.pk,
                action="CREATED",
            ).exists()
        )
        self.assertTrue(
            CustomerTimelineEvent.objects.filter(
                customer_account=self.customer,
                source_id=task.pk,
                event_type="TASK_CREATED",
            ).exists()
        )
        self.assertEqual(response.data["data"]["source"]["type"], "CUSTOMER")

    def test_task_source_outside_customer_scope_returns_not_found(self):
        response = self.client.post(
            "/api/v1/tasks/",
            {
                "assignee_employee_id": str(self.employee.pk),
                "title": "越权任务",
                "source_type": "CUSTOMER",
                "source_id": str(self.other_customer.pk),
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(BusinessTask.objects.filter(title="越权任务").exists())

    def test_task_list_contains_only_assigned_or_created_tasks(self):
        assigned = BusinessTask.objects.create(
            assignee_employee=self.employee,
            created_by_employee=self.other_employee,
            title="分配给我",
        )
        created = BusinessTask.objects.create(
            assignee_employee=self.other_employee,
            created_by_employee=self.employee,
            title="我创建的",
        )
        hidden = BusinessTask.objects.create(
            assignee_employee=self.other_employee,
            created_by_employee=self.other_employee,
            title="无关任务",
        )

        response = self.client.get("/api/v1/tasks/")

        returned_ids = {item["id"] for item in response.data["data"]}
        self.assertIn(str(assigned.pk), returned_ids)
        self.assertIn(str(created.pk), returned_ids)
        self.assertNotIn(str(hidden.pk), returned_ids)

    def test_permanently_delete_task_removes_source_link(self):
        task = BusinessTask.objects.create(
            assignee_employee=self.employee,
            created_by_employee=self.employee,
            title="待永久删除任务",
        )
        CustomerTaskLink.objects.create(
            customer_account=self.customer,
            business_task=task,
            is_primary_source=True,
        )
        url = f"/api/v1/tasks/{task.pk}/"
        etag = self.client.get(url).headers["ETag"]

        response = self.client.delete(url, HTTP_IF_MATCH=etag)

        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(BusinessTask.objects.filter(pk=task.pk).exists())
        self.assertFalse(CustomerTaskLink.objects.filter(business_task=task).exists())
        self.assertTrue(CustomerAccount.objects.filter(pk=self.customer.pk).exists())

    def test_explicit_task_scopes_keep_my_and_created_tasks_separate(self):
        assigned = BusinessTask.objects.create(
            assignee_employee=self.employee,
            created_by_employee=self.other_employee,
            title="负责人是我",
        )
        created = BusinessTask.objects.create(
            assignee_employee=self.other_employee,
            created_by_employee=self.employee,
            title="创建人是我",
        )

        mine = self.client.get("/api/v1/tasks/?scope=ME")
        mine_ids = {item["id"] for item in mine.data["data"]}
        self.assertIn(str(assigned.pk), mine_ids)
        self.assertNotIn(str(created.pk), mine_ids)

        created_by_me = self.client.get("/api/v1/tasks/?scope=CREATED_BY_ME")
        created_ids = {item["id"] for item in created_by_me.data["data"]}
        self.assertIn(str(created.pk), created_ids)
        self.assertNotIn(str(assigned.pk), created_ids)

    def test_task_state_machine_and_etag(self):
        task = BusinessTask.objects.create(
            assignee_employee=self.employee,
            created_by_employee=self.employee,
            title="状态任务",
        )
        url = f"/api/v1/tasks/{task.pk}/"
        etag = self.client.get(url).headers["ETag"]

        missing = self.client.post(f"{url}start/", {}, format="json")
        started = self.client.post(
            f"{url}start/",
            {"note": "开始处理"},
            format="json",
            HTTP_IF_MATCH=etag,
        )
        completed = self.client.post(
            f"{url}complete/",
            {"note": "处理完成"},
            format="json",
            HTTP_IF_MATCH=started.headers["ETag"],
        )
        invalid = self.client.post(
            f"{url}start/",
            {},
            format="json",
            HTTP_IF_MATCH=completed.headers["ETag"],
        )

        self.assertEqual(missing.status_code, 428)
        self.assertEqual(started.status_code, 200, started.data)
        self.assertEqual(completed.status_code, 200, completed.data)
        self.assertEqual(completed.data["data"]["status"], "COMPLETED")
        self.assertIsNotNone(completed.data["data"]["completed_at"])
        self.assertEqual(invalid.status_code, 409)

    def test_complete_closes_scheduled_reminders(self):
        task = BusinessTask.objects.create(
            assignee_employee=self.employee,
            created_by_employee=self.employee,
            title="提醒关闭任务",
        )
        reminder = TaskReminder.objects.create(business_task=task, remind_at=timezone.now())
        url = f"/api/v1/tasks/{task.pk}/"
        etag = self.client.get(url).headers["ETag"]

        response = self.client.post(
            f"{url}complete/",
            {"note": "已处理"},
            format="json",
            HTTP_IF_MATCH=etag,
        )

        self.assertEqual(response.status_code, 200, response.data)
        reminder.refresh_from_db()
        self.assertEqual(reminder.status, "CLOSED")
        self.assertIsNotNone(reminder.closed_at)

    def test_reassign_changes_assignee_and_terminal_task_cannot_be_edited(self):
        task = BusinessTask.objects.create(
            assignee_employee=self.employee,
            created_by_employee=self.employee,
            title="待转派任务",
        )
        url = f"/api/v1/tasks/{task.pk}/"
        etag = self.client.get(url).headers["ETag"]
        reassigned = self.client.post(
            f"{url}reassign/",
            {
                "assignee_employee_id": str(self.other_employee.pk),
                "reason": "改由其他员工处理",
            },
            format="json",
            HTTP_IF_MATCH=etag,
        )
        cancelled = self.client.post(
            f"{url}cancel/",
            {},
            format="json",
            HTTP_IF_MATCH=reassigned.headers["ETag"],
        )
        edit_terminal = self.client.patch(
            url,
            {"title": "不应修改"},
            format="json",
            HTTP_IF_MATCH=cancelled.headers["ETag"],
        )

        self.assertEqual(reassigned.status_code, 200, reassigned.data)
        self.assertEqual(
            reassigned.data["data"]["assignee"]["id"],
            str(self.other_employee.pk),
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.data)
        self.assertEqual(edit_terminal.status_code, 409)


class TaskSourceOptionsApiTests(TaskApiFixture):
    """任务来源选项：每种来源都能查询，且只返回有权限、未归档的对象。"""

    url = "/api/v1/task-source-options/"

    def setUp(self):
        super().setUp()
        for app_label, codename in (
            ("customers", "view_customeraccount"),
            ("quotations", "view_quotationversion"),
            ("samples", "view_samplerequest"),
        ):
            self.user.user_permissions.add(
                Permission.objects.get(content_type__app_label=app_label, codename=codename)
            )

    def create_quotation_version(self, customer, number, archived_at=None):
        entity = CustomerTransactionEntity.objects.create(
            customer_account=customer, entity_code=f"{number}_ENTITY", legal_name="测试主体",
        )
        quotation = Quotation.objects.create(
            customer_account=customer, transaction_entity=entity, owner_employee=self.employee,
            quotation_number=number, archived_at=archived_at,
        )
        return QuotationVersion.objects.create(quotation=quotation, version_number=1, currency_code="USD")

    def create_sample(self, customer, number, *product_names):
        sample = SampleRequest.objects.create(
            customer_account=customer, owner_employee=self.employee, requested_by_employee=self.employee,
            request_number=number, requested_at=timezone.now(),
        )
        for line_number, name in enumerate(product_names, start=1):
            SampleItem.objects.create(
                sample_request=sample, line_number=line_number, product_description_snapshot=name,
                requested_quantity=1, unit_code="PCS",
            )
        return sample

    def options(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_quotation_versions_exclude_archived_quotations_and_other_customers(self):
        version = self.create_quotation_version(self.customer, "QT-SOURCE-1")
        self.create_quotation_version(self.customer, "QT-SOURCE-ARCHIVED", archived_at=timezone.now())
        self.create_quotation_version(self.other_customer, "QT-SOURCE-OTHER")

        self.assertEqual(self.options(source_type="QUOTATION_VERSION"), [{
            "type": "QUOTATION_VERSION",
            "id": str(version.pk),
            "customer_id": str(self.customer.pk),
            "code": "QT-SOURCE-1 V1",
            "title": "QT-SOURCE-1",
        }])
        self.assertEqual(self.options(source_type="QUOTATION_VERSION", q="没有这个单号"), [])

    def test_samples_show_product_names_and_can_be_searched_by_them(self):
        # 同一产品的不同颜色是多行明细，只算一项产品。
        self.create_sample(self.customer, "SP-SOURCE-1", "折叠椅", "折叠椅", "吧台凳")
        self.create_sample(self.customer, "SP-SOURCE-2", "餐椅")
        self.create_sample(self.customer, "SP-SOURCE-3")
        self.create_sample(self.other_customer, "SP-SOURCE-OTHER", "折叠椅")

        self.assertEqual(
            {item["code"]: item["title"] for item in self.options(source_type="SAMPLE_REQUEST")},
            {"SP-SOURCE-1": "折叠椅等2项产品", "SP-SOURCE-2": "餐椅", "SP-SOURCE-3": "SP-SOURCE-3"},
        )
        for keyword in ("折叠", "SOURCE-1"):
            with self.subTest(keyword=keyword):
                found = self.options(source_type="SAMPLE_REQUEST", q=keyword)
                self.assertEqual([item["code"] for item in found], ["SP-SOURCE-1"])

    def test_all_sources_are_returned_when_type_is_omitted(self):
        self.create_quotation_version(self.customer, "QT-SOURCE-ALL")
        self.create_sample(self.customer, "SP-SOURCE-ALL", "餐椅")

        self.assertEqual({item["type"] for item in self.options()}, {"CUSTOMER", "QUOTATION_VERSION", "SAMPLE_REQUEST"})

    def test_every_source_type_can_be_queried(self):
        for source_type in ("CUSTOMER", "COMMUNICATION", "INQUIRY", "QUOTATION_VERSION", "SAMPLE_REQUEST"):
            with self.subTest(source_type=source_type):
                self.options(source_type=source_type, q="任务", customer_id=str(self.customer.pk))
