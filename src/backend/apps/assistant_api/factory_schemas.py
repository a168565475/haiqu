"""厂长 MCP 工具白名单。工具发现和调用入口使用同一份输入定义。"""
from functools import lru_cache

from jsonschema import Draft202012Validator

from apps.outsourcing.tube_models import PriceUnit
from apps.workshop_config.models import PlanCategory
from apps.workshop_reporting.models import WageSchemeLineStatus, WorkCountingMode
from .write_tubes import SOURCES


def obj(properties, *required):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


def rows(item):
    return {'type': 'array', 'items': item, 'minItems': 1}


ID = {'type': 'string', 'format': 'uuid'}
OPTIONAL_ID = {'type': ['string', 'null'], 'format': 'uuid'}
DATE = {'type': 'string', 'format': 'date'}
OPTIONAL_DATE = {'type': ['string', 'null'], 'format': 'date'}
TEXT = {'type': 'string'}
COUNT = {'type': ['integer', 'string'], 'minimum': 0, 'pattern': '^[0-9]+$'}
DECIMAL = {'type': ['number', 'string'], 'minimum': 0, 'pattern': '^[0-9]+([.][0-9]+)?$'}
REASON = obj({'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}, 'reason')
WAIVER = {'type': 'string', 'maxLength': 1000, 'description': '需要订金且尚未到账时，必须由本人提供放行原因。'}

READS = {
    'me': ('查询本人当前员工身份、岗位、权限与数据范围。', obj({})),
    'daily-brief': ('读取当日生产简报，含交期、缺料、到货、外发、报工、待办及明日安排。', obj({})),
    'overview': ('查询今日在产任务数、产量、交期风险和待处理数。', obj({})),
    'delivery-risks': ('按紧急程度查询交期风险和工序卡点，days 为向前看的天数，省略采用 ERP 配置。',
                       obj({'days': {'type': 'integer', 'minimum': 0, 'maximum': 365}})),
    'production-progress': ('列出在产任务的单号、ID、产品、工序进度及今日产量。', obj({})),
    'material-shortages': ('按任务查看缺料数量及今日、明日预计到货。', obj({})),
    'outsourcing-status': ('查看在外加工、超期未回和今日预计回货。', obj({})),
    'workforce-today': ('读取今日出勤、未报工和报工异常。', obj({})),
    'action-items': ('查询待办和跟进状态。remind_only 为 true 时只列本人到期提醒。',
                     obj({'remind_only': {'type': 'boolean'}})),
    'task-detail': ('按完整生产任务单号或任务 ID 查询产品、交付批次、排产及工序进度，二选一。', {
        **obj({'id': ID, 'task_number': {'type': 'string', 'minLength': 1, 'maxLength': 50}}),
        'minProperties': 1, 'maxProperties': 1,
    }),
}

PLAN_LINE = obj({
    'part_name': TEXT, 'component_identity': ID, 'factory_name': TEXT, 'factory_id': ID,
    'quantity': {'type': 'integer', 'minimum': 1},
    'unit_price': {**DECIMAL, 'description': '仅本次新单的加工单价，最多两位小数。'},
    'price_unit': {'type': 'string', 'enum': PriceUnit.values}, 'expected_return_date': DATE,
}, 'quantity', 'unit_price')
PLAN_LINE['allOf'] = [
    {'oneOf': [{'required': ['part_name']}, {'required': ['component_identity']}]},
    {'oneOf': [{'required': ['factory_name']}, {'required': ['factory_id']}]},
]
PLAN = obj({
    'task_number': TEXT, 'schedule_product_id': ID, 'planned_dispatch_date': DATE,
    'expected_return_date': DATE, 'remark': TEXT, 'lines': {**rows(PLAN_LINE), 'maxItems': 500},
}, 'task_number', 'planned_dispatch_date', 'expected_return_date', 'lines')

LIGHT = {
    'ack': ('确认已知样品待办，id 为待办 ID。', {}),
    'snooze': ('延后样品待办提醒，id 为待办 ID。remind_at 填含时区的未来时间。',
               {'remind_at': {'type': 'string', 'format': 'date-time'}}),
    'assign': ('将样品待办指派给有权处理的在职员工，id 为待办 ID。', {'assignee_id': ID}),
}

SCHEDULE_ITEM = obj({
    'product_line_id': ID, 'planned_quantity': {'type': 'integer', 'minimum': 1}, 'craft_ids': rows(ID),
    'material_inbound_date': DATE, 'metal_return_date': DATE, 'sewing_return_date': DATE,
    'finished_inbound_date': DATE,
}, 'product_line_id', 'planned_quantity', 'craft_ids', 'material_inbound_date', 'metal_return_date',
    'sewing_return_date', 'finished_inbound_date')
SCHEDULE = {'items': rows(SCHEDULE_ITEM), 'planned_start_date': OPTIONAL_DATE, 'planned_end_date': OPTIONAL_DATE}
WAGE_LINE = obj({
    'craft_id': ID, 'operation_id': ID, 'bom_line_id': OPTIONAL_ID, 'bom_line_ids': rows(ID),
    'display_name': TEXT, 'production_description': TEXT, 'declared_price': DECIMAL, 'note': TEXT,
    'counting_mode': {'type': 'string', 'enum': WorkCountingMode.values},
    'status': {'type': 'string', 'enum': WageSchemeLineStatus.values},
}, 'craft_id', 'operation_id', 'display_name', 'declared_price')
ASSIGNMENT = {'schedule_product_id': ID, 'work_item_id': ID}
PUNCH = {'confirm_plan_completion': {'type': 'boolean'}}

# 只声明单项操作允许的字段。单据版本、来源哈希、客户价和财务数据不由模型提交。
OPERATIONS_INPUT = {
    'tube-dispatch': ('按喷塑总单 ID 分批发货。库存来源填库区，原管按整根换算。', obj({
        'source_kind': {'type': 'string', 'enum': list(SOURCES)}, 'zone_id': OPTIONAL_ID,
        'actual_dispatch_date': DATE, 'remark': TEXT,
        'lines': rows(obj({'component_identity': ID, 'factory_id': ID, 'quantity': COUNT},
                          'component_identity', 'factory_id', 'quantity')),
    }, 'source_kind', 'actual_dispatch_date', 'lines')),
    'tube-receive': ('按喷塑总单 ID 收货。正数实收需仓库及所属库区，累计达标自动完成。', obj({
        'receipt_date': DATE, 'warehouse_id': OPTIONAL_ID, 'remark': TEXT,
        'lines': rows(obj({'order_line_id': ID, 'received_quantity': COUNT, 'zone_id': OPTIONAL_ID},
                          'order_line_id', 'received_quantity')),
    }, 'receipt_date', 'lines')),
    'tube-quantity': ('按喷塑总单 ID 调整计划数量，传入全部原单部位。', obj({
        'lines': rows(obj({'order_line_id': ID, 'quantity': COUNT}, 'order_line_id', 'quantity')),
    }, 'lines')),
    'punch-group': ('按生产任务 ID、日期和整组待核行 ID 确认打卡并生成报工。',
                    obj({**PUNCH, 'date': DATE, 'row_ids': rows(ID)}, 'date', 'row_ids')),
    'punch-row': ('按待核打卡行 ID 确认原数量并报工。', obj(PUNCH)),
    'task-submit': ('提交一张生产任务，id 为任务 ID。', obj({})),
    'task-pmc': ('执行 PMC 确认，id 为任务 ID，follower_ids 为在岗跟单员 ID。',
                 obj({'follower_ids': rows(ID)}, 'follower_ids')),
    'task-start': ('按任务 ID 开工，须有有效排产且各产品最新 BOM 已确认。', obj({'waiver_reason': WAIVER})),
    'task-pause': ('按任务 ID 暂停生产。', REASON),
    'task-resume': ('按任务 ID 恢复生产。', REASON),
    'task-finish': ('按任务 ID 完结。普通任务填原因，关联销售订单须填实际数量与良品数量，异常另填原因。',
                    obj({'reason': TEXT, 'actual_quantity': DECIMAL, 'actual_good_quantity': DECIMAL})),
    'task-cancel': ('按任务 ID 取消生产任务。', REASON),
    'schedule-create': ('按任务 ID 新建排产，同时按 ERP 规则开工。',
                        obj({**SCHEDULE, 'waiver_reason': WAIVER}, 'items')),
    'schedule-update': ('按排产单 ID 修改整张排产，传齐产品行。', obj(SCHEDULE, 'items')),
    'schedule-void': ('按排产单 ID 作废排产。', REASON),
    'schedule-complete': ('按排产单 ID 完结排产，要求四项进度均达标。', REASON),
    'wage-create': ('按生产任务产品行 ID 建单产品新工价方案，只填本次申报工价。', obj({
        'workshop_id': ID, 'craft_ids': rows(ID), 'schedule_product_id': OPTIONAL_ID,
        'operation_product_name': TEXT, 'remark': TEXT, 'lines': rows(WAGE_LINE),
    }, 'workshop_id', 'craft_ids', 'lines')),
    'wage-submit': ('按工价方案 ID 将新方案送审。', obj({'comment': TEXT})),
    'wage-approve': ('按工价方案 ID 批准他人创建且由他人送审的新方案。',
                     obj({'effective_from': DATE, 'effective_to': OPTIONAL_DATE, 'comment': TEXT})),
    'assignment-adjust': ('按员工 ID 在本车间调整一道可派工序，add、remove 二选一，装配新增须填生产线。', obj({
        'category': {'type': 'string', 'enum': PlanCategory.values},
        'add': {**rows(obj({**ASSIGNMENT, 'production_line': {'type': 'integer', 'minimum': 1, 'maximum': 3}},
                            *ASSIGNMENT)), 'maxItems': 1},
        'remove': {**rows(obj(ASSIGNMENT, *ASSIGNMENT)), 'maxItems': 1},
    }, 'category')),
    'sample-review': ('按样品申请 ID 批准或退回，退回须填写意见。', obj({
        'decision': {'type': 'string', 'enum': ['approve', 'return']}, 'note': TEXT,
    }, 'decision', 'note')),
}


def write_schema(properties):
    schema = obj({
        **properties,
        'idempotency_key': {'type': 'string', 'minLength': 1, 'maxLength': 128, 'pattern': r'\S',
                            'description': '为本次业务生成唯一键，预览、执行及重试使用相同值。'},
        'phase': {'type': 'string', 'enum': ['preview', 'execute']},
        'confirmed': {'type': 'boolean', 'const': True},
        'confirmation': {'type': 'string', 'minLength': 1, 'maxLength': 2048, 'description': '原样传回预览凭据。'},
    }, *properties, 'phase', 'idempotency_key')
    schema['if'] = {'properties': {'phase': {'const': 'execute'}}}
    schema['then'] = {'required': ['confirmed', 'confirmation']}
    schema['else'] = {'not': {'anyOf': [{'required': ['confirmed']}, {'required': ['confirmation']}]}}
    return schema


@lru_cache(maxsize=1)
def catalog():
    specs = dict(READS)
    specs['tube-create'] = ('新建管材喷塑委外总单，不占用库存。每行用名称或 ID 指定一家加工厂和一个部位。',
                            write_schema({'order': PLAN}))
    for action, (description, fields) in LIGHT.items():
        specs[action] = description, write_schema({'id': ID, **fields})
    for action, (description, params) in OPERATIONS_INPUT.items():
        specs[action] = description, write_schema({'id': ID, 'parameters': params})

    tools = {}
    for action, (description, schema) in specs.items():
        name = 'factory_' + action.replace('-', '_')
        reading = action in READS
        if not reading:
            description += '先 preview 展示影响，等本人明确确认后才可按原参数 execute。'
        Draft202012Validator.check_schema(schema)
        spec = {'name': name, 'description': description, 'inputSchema': schema,
                'annotations': {'readOnlyHint': reading, 'openWorldHint': False,
                                'destructiveHint': not reading, 'idempotentHint': True}}
        tools[name] = (action, spec, Draft202012Validator(schema))
    return tools
