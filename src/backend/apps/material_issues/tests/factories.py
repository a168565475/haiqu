from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from rest_framework.test import APIClient

from apps.organizations.models import Employee
from apps.procurement.models import PurchaseTrackingPolicy
from apps.production_scheduling.tests.test_production_scheduling_api import ensure_schedule_test_references
from apps.reference_data.models import ProductCategory, ProductionUnit
from apps.workshop_config.models import Workshop


def ensure_stock_test_references():
    # 事务测试之间会清空业务表，只补齐领料所用的基础资料。
    ensure_schedule_test_references()
    PurchaseTrackingPolicy.objects.get_or_create(key="default")
    ProductionUnit.objects.get_or_create(unit_name="PCS", defaults={"unit_code": "U3-PCS"})
    ProductCategory.objects.get_or_create(category_name="管材", item_type="MATERIAL")
    for name in ("金工车间", "车缝车间", "装配车间"):
        Workshop.objects.get_or_create(name=name, defaults={"status": "ACTIVE"})


def issue_review_client(user=None):
    if user is None:
        user = get_user_model().objects.create_user(username="issue_warehouse_reviewer")
        Employee.objects.create(user=user, employee_code="ISSUE_REVIEWER", display_name="领料审核员")
        user.user_permissions.set(Permission.objects.filter(
            content_type__app_label__in=["material_issues", "production_tasks"],
            codename__in=["view_materialissue", "view_all_materialissue", "review_materialissue",
                          "view_productiontask", "view_all_productiontask"],
        ))
    client = APIClient()
    client.force_authenticate(user)
    return client
