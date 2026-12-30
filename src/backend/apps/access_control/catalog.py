from django.contrib.auth.models import Permission
from rest_framework.exceptions import ValidationError

from apps.assistant.permissions import ASSISTANT_PERMISSIONS
from apps.business_purchasing.permissions import BUSINESS_PURCHASING_PERMISSIONS, OWN_SCOPED
from apps.knowledge_base.permissions import KNOWLEDGE_BASE_PERMISSIONS

from .catalog_codes import PERMISSION_CODES as BASE_PERMISSION_CODES
from .catalog_extras import EXTRA_OPERATIONS
from .outreach_permissions import OUTREACH_PERMISSIONS
from .presentation import presentation

# 已有全局读取码供全权限角色使用；普通车间角色继续使用资源范围。
FULL_DATA_CODES = (
    'boms.view_all_bom', 'customers.view_all_customer',
    'production_tasks.view_all_productiontask', 'production_scheduling.view_all_productionschedule',
    'material_issues.view_all_materialissue', 'outsourcing.view_all_outsourcingfactory',
    'samples.view_all_samplerequest',
    'workshop_reporting.view_all_wagescheme', 'workshop_reporting.view_all_workreport',
    'workshop_config.view_workshop', 'samples.view_sample_procurement', 'customers.manage_customer_access',
)

PERMISSION_CODES = tuple(sorted(set(BASE_PERMISSION_CODES) | set(FULL_DATA_CODES) | set(OUTREACH_PERMISSIONS)
    | set(KNOWLEDGE_BASE_PERMISSIONS) | set(ASSISTANT_PERMISSIONS) | set(BUSINESS_PURCHASING_PERMISSIONS) | {'organizations.manage_organization', 'workshop_reporting.delete_workreport', 'procurement.add_supplierpurchasesheet', 'procurement.change_supplierpurchasesheet', 'procurement.manage_packagingpurchase',
    'outsourcing.manage_cutpieceprinting', 'outsourcing.pickup_printed_pieces', 'outsourcing.dispatch_cut_pieces', 'preferences.view_savedview', 'preferences.add_savedview', 'preferences.change_savedview',
    'production_tasks.view_productiontaskcost', 'production_tasks.manage_productiontaskexpense',
    'production_task_imports.import_production_task'} | {f"access_control.{code}" for code, _, _ in EXTRA_OPERATIONS}))

SALES_APPS = {"customers", "inquiries", "quotations", "sales_orders", "crm"}
MODULE_NAMES = {
    "assistant": "企业智能体",
    "business_purchasing": "业务采购",
    "outreach": "获客",
    "knowledge_base": "知识库",
    "finance": "财务管理",
    "access_control": "账号与授权管理",
    "organizations": "部门与组织",
    "attendance": "考勤管理",
    "wecom": "工作日志",
    "customers": "客户与联系人", "inquiries": "询盘", "quotations": "报价",
    "sales_orders": "销售订单", "crm": "沟通与客户动态", "samples": "样品",
    "products": "产品与原料", "boms": "BOM", "production_tasks": "生产订单",
    "production_scheduling": "计划排产", "material_issues": "领料与金工流转",
    "procurement": "采购与供应商", "inventory": "库存与仓库", "outsourcing": "外协",
    "workshop_config": "车间配置", "workshop_reporting": "工价与报工",
    "workflow": "任务与审批", "reference_data": "基础配置", "audit": "审计",
    "preferences": "个人保存视图", "material_catalog": "原料管理", "product_catalog": "产品管理",
}
EXTRA_MODULES = {f"access_control.{code}": module for code, _label, module in EXTRA_OPERATIONS}
EXTRA_MODULES.update(dict.fromkeys(OUTREACH_PERMISSIONS, 'outreach'))
EXTRA_MODULES['production_task_imports.import_production_task'] = 'production_tasks'
EXTRA_MODULES['wecom.print_approval'] = 'finance'
# Existing import/export implementations use dedicated codes. Their grants follow
# create/view respectively; overwrites still need change + object scope at use sites.
IMPLIED = {
    "quotations.view_quotation": ("quotations.export_quotation",),
    "customers.add_customercontact": ("customers.import_customercontact",),
}


def module_for(code):
    return EXTRA_MODULES.get(code, code.split(".", 1)[0])


def scopes_for(code):
    from .resource_scopes import configured, scope_kind
    from .role_policy import CUT_PIECE_PRINTING, FOLLOWED_TASK_PERMISSIONS, PACKAGING_PERMISSION, STATEMENT_OWN_PERMISSIONS
    if code in OWN_SCOPED:
        return ('OWN', 'TEAM', 'ALL')
    if code == PACKAGING_PERMISSION:
        return ('FOLLOWED',)
    if code == CUT_PIECE_PRINTING:  # 跟单办本人跟的单；厂长、外协办全部
        return ('MODULE', 'FOLLOWED')
    if code in STATEMENT_OWN_PERMISSIONS:
        return ('MODULE', 'OWN')
    followed = ('FOLLOWED',) if code in FOLLOWED_TASK_PERMISSIONS else ()
    if configured() and scope_kind(code):
        if code.startswith('outsourcing.') and 'outsourcingorder' in code:
            return ('MODULE', 'CRAFT', 'WORKSHOP', 'STOCK') + followed
        return ('MODULE', scope_kind(code)) + followed
    if module_for(code) == 'preferences':
        return ('OWN',)
    if 'businesstask' in code and module_for(code) == 'workflow':
        return ('OWN', 'TEAM', 'ALL')
    if module_for(code) == 'samples' and not any(part in code for part in ('inventory', 'procurement')):
        return ('OWN', 'TEAM', 'ALL', 'MODULE')
    # Templates/tags are shared configuration even when owned by a sales app.
    if module_for(code) in SALES_APPS and not any(x in code for x in ("template", "customertag", "containerconfig")):
        return ("OWN", "TEAM", "ALL")
    return ("MODULE",) + followed


def permission_code(permission):
    return f"{permission.content_type.app_label}.{permission.codename}"


def _permissions(codes):
    # 权限表含所有模型的默认权限，先按代码筛选，避免每次请求整表读取。
    pairs = [code.split(".", 1) for code in codes]
    return Permission.objects.filter(content_type__app_label__in={app for app, _ in pairs},
                                     codename__in={codename for _, codename in pairs})


def permission_map(codes=None):
    if codes is None:
        codes = set(PERMISSION_CODES) | {p for values in IMPLIED.values() for p in values}
    if not codes:
        return {}
    return {permission_code(p): p for p in _permissions(codes).select_related("content_type")
            if permission_code(p) in codes}


def available_codes():
    """已完成迁移、可以授予的业务权限，按目录顺序返回；不生成目录里的中文说明，供每次请求使用。"""
    found = permission_map(set(PERMISSION_CODES))
    return [code for code in PERMISSION_CODES if code in found]


def catalog():
    permissions = permission_map()
    return [{
        "code": code, "module": module_for(code),
        "module_name": MODULE_NAMES[module_for(code)],
        **presentation(code, permissions.get(code), module_for(code)),
        "scopes": scopes_for(code), "available": code in permissions,
        "integration_stage": 4 if module_for(code) in SALES_APPS else 5,
        "implied_permissions": list(IMPLIED.get(code, ())),
    } for code in PERMISSION_CODES]


def validate_grants(rows):
    permissions = permission_map()
    seen = set()
    result = []
    for row in rows:
        code, scope = row["permission"], row["scope"]
        if code not in PERMISSION_CODES or code not in permissions:
            raise ValidationError({"grants": f"未开放的业务权限：{code}"})
        if scope not in scopes_for(code):
            raise ValidationError({"grants": f"{code} 不支持范围 {scope}"})
        if (code, scope) in seen:
            raise ValidationError({"grants": "同一权限与范围不可重复。"})
        seen.add((code, scope))
        result.append((permissions[code], scope))
    return result


def projected_permission_ids(grants):
    grants = list(grants)
    permissions = permission_map({child for permission, _scope in grants
                                  for child in IMPLIED.get(permission_code(permission), ())})
    ids = set()
    for permission, _scope in grants:
        ids.add(permission.pk)
        for code in IMPLIED.get(permission_code(permission), ()):
            if code not in permissions:
                raise ValidationError({"grants": f"缺少关联权限 {code}，请先完成迁移。"})
            ids.add(permissions[code].pk)
    return ids
