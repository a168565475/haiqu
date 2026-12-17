"""为单张生产任务整理需厂长确认的分工，不选定人员、不通知员工。"""
from collections import defaultdict

from apps.access_control.production_role_templates import DIRECTORS
from apps.access_control.selectors import employees_with_directory_context
from apps.material_issues.scopes import PLAN_WORKSHOP_NAMES
from apps.organizations.models import RoleProfile
from apps.organizations.selectors import active_role_employees
from apps.workflow.factory_access import assignees, is_manager
from apps.workflow.factory_selectors import OPEN, work_state
from .inspection import LEVELS
from .inspection_production import STAGES
from .models import ACT


# 同一类材料、同一车间的多个工项合并询问。先核实原始凭证，再由 PMC 评估交期。
STEPS = {
    'work': ('', '原工作负责人', '核对已有工作进展',
             '说明已完成内容、剩余事项、卡点和下次反馈时间。', '目前哪一步需要协调？最迟何时能给出结果？'),
    'materials': ('WAREHOUSE_KEEPER', '仓管', '核对备料和可领数量',
                  '分材料列出需求、已领、待发或预留、可领量及实际缺口，注明单位。',
                  '未领的材料中，哪些今天能发？哪些确实需要采购补料？'),
    'quality': ('QUALITY', '品质', '核对到货检验和退料处置',
                '列明待检、合格、需退回数量和预计放行时间。', '哪批材料可以先放行？要退回的材料何时能完成交接？'),
    'purchase': ('PURCHASING', '采购', '落实到货或补料计划',
                 '按材料说明未到或需补数量、分批到货时间和可核实凭证。', '已与供应商确认哪批能先到？还差多少，预计何时到齐？'),
    'outside': ('OUTSOURCING', '外协', '核对外发回货和交接',
                '按单号和部位列明实发、合格实收、仍在外的数量及下一批回货时间。',
                '哪些部位能先回一批供后道开工？余量什么时候回齐？'),
    'stage': ('', '车间主任', '核对现场进度和报工',
              '分工序核实现场在制、已完未报、仍待完成的数量和下道交接时间。', '现场已完成多少？还有哪些工项未报，何时可以交给后道？'),
    'inbound': ('WAREHOUSE_KEEPER', '成品仓管', '核对成品入库',
                '逐款对照完工、实物交接和已确认入库的数量，列明差额和预计入库时间。', '还有多少待交接或待入库？对应的入库单据是什么？'),
    'plan': ('PMC', '生产计划员', '核实开工和交付安排',
             '按任务或交付批次核对计划、当前可交数量、最晚交接时间和需厂长决策的事项。',
             '现有排产和现场条件能否满足开工与交期？还有哪些条件需要先落实？'),
}
ROUTES = {
    'WORK_PROGRESS': ('work',), 'MATERIAL_UNISSUED': ('materials',), 'PURCHASE_OVERDUE': ('purchase',),
    'MATERIAL_PENDING_QUALITY': ('quality',), 'MATERIAL_QUALITY_RETURN': ('quality', 'purchase'),
    'OUTSIDE_RETURN': ('outside',), 'STAGE_DELAY': ('stage',), 'INBOUND_PENDING': ('inbound',),
    'START_DELAY': ('plan',), 'UNSCHEDULED': ('plan',), 'MISSING_BATCH': ('plan',),
    'DELIVERY_GAP': ('inbound', 'plan'),
    'report_backlog': ('stage',), 'report_over_limit': ('stage',), 'report_missing': ('stage',),
    'report_no_punch': ('stage',),
}


def _director(stage):
    group = next((code for code, label in STAGES.items() if stage in (code, label)), None)
    shop = PLAN_WORKSHOP_NAMES.get(group, stage)
    return next((code for code, name in DIRECTORS.items() if name == shop), '')


def _candidates(request, codes):
    """取可指派员工与当前任职的交集，不能按姓名、工作经历或工序名称推测负责人。"""
    result = defaultdict(list)
    if not codes:
        return result
    roles = dict(RoleProfile.objects.filter(role_code__in=codes).values_list('pk', 'role_code'))
    employees = assignees(request).filter(pk__in=active_role_employees(*sorted(codes))).select_related('workshop')
    for employee in employees_with_directory_context(employees).order_by('display_name', 'pk'):
        department = next((a.organization_unit.unit_name for a in employee._directory_departments if a.is_primary), '')
        for assignment in employee._directory_roles:
            code = roles.get(assignment.role_profile_id)
            if code:
                result[code].append({'id': str(employee.pk), 'name': employee.display_name,
                                     'department': employee.workshop.name if employee.workshop_id else department})
    return result


def suggest_actions(request, task, risks, works, warnings):
    """调用方已核对任务及关联工作的读取权限。所有建议均须单独预览、确认。"""
    if task.status == 'CANCELLED':
        warnings.append('任务已取消，请核对遗留工作，不建议新增安排。')
        return []
    grouped = defaultdict(list)
    for risk in risks:
        for step in ROUTES.get(risk['rule'], ()):
            role = _director(risk['stage']) if step == 'stage' else STEPS[step][0]
            grouped[step, role].append(risk)
    if not grouped:
        # 无可用预警也不能证明全部开工条件齐备或已经履约。
        grouped['plan', 'PMC'] = []
    writable = (getattr(request, 'factory_connection', None) != 'reader'
                and ACT in getattr(getattr(request, 'auth', None), 'scopes', ()) and is_manager(request, write=True))
    if not writable:
        warnings.append('当前连接没有安排工作权限，只提供岗位建议，不展示候选人。')
    directory = _candidates(request, {code for _, code in grouped if code} if writable else set())
    pending = [w for w in works if w.production_task_id == task.pk and work_state(w) in (*OPEN, 'SUBMITTED')]
    drafts = []
    for step in STEPS:
        for _, code in sorted(key for key in grouped if key[0] == step):
            reasons = grouped[step, code]
            _, role, subject, criteria, question = STEPS[step]
            if code in DIRECTORS:
                role = DIRECTORS[code] + '主任'
                subject = DIRECTORS[code] + subject
                stages = [label for key, label in STAGES.items() if any(r['stage'] in (key, label) for r in reasons)]
                if stages:
                    question = '请核对' + '、'.join(stages) + '工序。' + question
            title = f'{task.task_number} {subject}'
            people = directory[code]
            ids = {person['id'] for person in people}
            related = [{'id': str(w.pk), 'number': w.task.task_number, 'status': work_state(w)} for w in pending
                       if step == 'work' or w.task.title == title or str(w.task.assignee_employee_id) in ids]
            if not writable:
                next_step, needs = '仅供厂长参考。', []
            elif related:
                next_step = '先核对已有工作是否覆盖本项。已追问的等反馈，已提交的先复核，避免重复指派。'
                needs = ['确认对应的工作编号及是否需要补问']
            elif step == 'work':
                next_step = '先核实工作编号与当前状态，不能仅凭旧预警重复安排。'
                needs = ['工作编号']
            else:
                next_step = '请先核实已有工作的范围。' if pending else ''
                next_step += '确认唯一负责人、反馈期限和验收要求后再逐项预览。'
                needs = ['确认负责人和部门' if people else '请提供可指派的负责人姓名', '反馈期限', '验收要求']
                if not code:
                    needs.insert(0, '确认负责车间')
            if reasons and not any(r.get('current', True) for r in reasons):
                next_step = '仅有既往巡检预警，请先复核原始凭证，确认问题是否仍存在。' + next_step
            drafts.append({
                'order': len(drafts) + 1, 'task_number': task.task_number, 'role': role, 'role_code': code,
                'severity': next((level for level in LEVELS if any(r['severity'] == level for r in reasons)), None),
                'rules': sorted({r['rule'] for r in reasons}), 'title': title, 'criteria': criteria, 'question': question,
                'candidates': people[:5], 'candidate_count': len(people) if writable else None,
                'existing_work': related, 'next_step': next_step, 'needs_confirmation': needs,
            })
    return drafts
