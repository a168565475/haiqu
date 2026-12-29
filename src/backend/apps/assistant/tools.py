"""智能体能用的工具清单：按本人权限给出、校验参数、只读执行、统一返回格式。"""
import json
import logging
import re
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from functools import cached_property
from uuid import UUID

from django.db import DatabaseError, transaction
from django.http import Http404
from django.utils import timezone
from jsonschema import Draft202012Validator
from rest_framework.exceptions import APIException

from apps.access_control.module_policy import has_permission
from apps.ai_gateway.llm.chat import ToolSpec
from apps.inventory.api.warehouse_board import can_read_stock
from apps.outreach.models import LeadStatus, UnfitReason
from apps.production_tasks.dashboard import source_permissions
from apps.production_tasks.models import ProductionTaskStatus

from . import action_tools, asks, exports, flow_tools, forms, lead_actions, lead_tools, leads, library_tools, memory, my_work, punch_tools, report_queries, schedule_tools, schedules, skills, task_numbers, tasks, todos, wage_tools, watches, web_search, work_tools
from . import tool_queries as queries
from .actions import WORK_STATUS
from .actor import ActorContext, ToolTimeout, actor_for, read_only
from .models import DraftForm
from .menu_pages import MISSING, PAGES
from .page_guides import GUIDES, HOW
from .names import known_names
from .ask_first import AskFirst
from .pages import PAGE_NAMES, GoToPage, resolve_page
from .proposals import MOST, enabled_actions
from .records import Record

logger = logging.getLogger(__name__)

TEXT = {"type": "string", "maxLength": 100}
DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$", "description": "日期，格式 YYYY-MM-DD"}
CLOCK = {"type": "string", "pattern": r"^\d{2}:\d{2}$", "description": "几点，格式 HH:MM，24 小时制；他说了几点才填。只说了明早、上午、中午前、下班前这种的不填，程序会按固定的钟点算；什么都没说按下午六点"}
# 默认不给：给了模型就会写进回答，而员工只认生产任务单号
def _with_numbers(what: str) -> dict:
    return {"with_numbers": {"type": "boolean", "description": f"他点名要{what}时才填 true"}}


PRIORITY = {"type": "string", "enum": list(work_tools.PRIORITY_WORDS), "description": "他说了急不急才填：URGENT 紧急，HIGH 高，NORMAL 普通"}
BY_DIGITS = "照抄他说的；他只说了数字的也照填，程序会对成完整的"
TASK_NUMBER = {"type": "string", "maxLength": 50, "description": f"生产任务单号，{BY_DIGITS}"}
TASK_NUMBERS = {"type": "array", "items": {"type": "string", "maxLength": 50}, "minItems": 1, "maxItems": 10,
                "description": f"生产任务单号，可以一次给多个，{BY_DIGITS}"}
# 工具不该返回的内容。各工具已经只挑需要的字段，这里再兜一层。
_FORBIDDEN = ("price", "amount", "cost", "currency", "salary", "wage", "freight", "phone", "mobile", "email")
# 给页面用的编号和地址，对模型没用，只占字数。
_NOISE = {"id", "href", "task_id", "schedule_id", "schedule_product_id", "craft_id", "requirement_id", "row_ids",
          "due_group", "is_plan", "record_type"}


def _object(properties, *required):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


@dataclass(frozen=True)
class Tool:
    name: str
    label: str  # 页面上显示“查了什么”
    description: str
    parameters: dict
    run: Callable[[ActorContext, dict], queries.Found]
    allowed: Callable[[ActorContext, dict], bool]  # 第二个参数是 source_permissions 的结果
    topic: str = ""  # 没有权限时，告诉模型这个人看不了哪类内容
    actions: tuple[str, ...] = ()  # 办事的工具：对应哪些操作，由“能办的事”名单开关，不在功能清单里
    makes_card: bool = False  # 用它会多一张确认卡
    deed: bool = False  # topic 说的是一件事（开单、暂停），不是一类内容：办不了不等于看不了
    still: dict[str, str] = field(default_factory=dict)  # 办不了这件事的人，用另一个查的办法（工具名）还能做什么；说明里指到了哪个就要写哪个
    way: bool = False  # 是查的办法，不是一类内容：没有权限时不单独说，说看不了哪类内容就够了
    isolation: str = "read"  # read 只读事务；write 只写本模块自己的表；own 自己管事务，里面查业务数据时另进只读

    @cached_property
    def validator(self):
        return Draft202012Validator(self.parameters)

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.parameters)


def _tasks(actor, granted):
    return granted["tasks"]


def _can_look(actor, granted) -> bool:
    """至少查得了一类内容。一样都查不了的人，转到后台也没有用。"""
    return any(granted.values()) or can_read_stock(actor) or queries.can_read_purchases(actor) or queries.can_read_boms(actor)


def blocked_topics(tools, disabled=(), *, deeds: bool = False) -> list[str]:
    """本人看不了的内容；``deeds`` 是办不了的事，两样要分开说：混在一起，“暂停和恢复生产任务”会被当成连哪张单停了也看不了。

    不说清楚，模型只会说“查不到”，员工会以为是 ERP 里没有。管理员还没开放的操作不算没有权限。"""
    opened = set(enabled_actions())
    return list(dict.fromkeys(tool.topic for name, tool in TOOLS.items() if tool.topic and tool.deed == deeds and not tool.way and name not in tools and name not in disabled
                              and (not tool.actions or opened & set(tool.actions))))


def still_able(actor: ActorContext, tools, topics, deeds) -> list[str]:
    """名单里写着看不了、办不了，字面上又像是他能办的：说清楚照样能办的是什么。

    只列名单的时候，PMC 要“每天报缺料”会被答成没有权限：他看不了的是领料缺口，缺料跟催只看采购，他有。"""
    granted, _ = source_permissions(actor)
    how = "；".join(words for name, words in (("run_flow", "他要整批捋一遍，用 run_flow"), ("schedule", "他要每天、每周报，用 schedule")) if name in tools)
    flows = [f"“{flow.name}”照样能办：{how}，直接去办。回答里讲明{flow.covers}" for flow in flow_tools.open_flows(actor, granted).values()
             if any(topic in flow.name + flow.when for topic in topics)] if how else []
    return flows + [words for tool in TOOLS.values() if tool.name not in tools and tool.topic in (*topics, *deeds) for name, words in tool.still.items() if name in tools]


def closed_topics(disabled) -> list[str]:
    """管理员还没开放的查询。"""
    return list(dict.fromkeys(tool.topic for name, tool in TOOLS.items() if tool.topic and name in disabled))


FLOW_FIRST = "要把这一类整批过一遍、又有 run_flow 可用时，先用它，不要从这里查起。"  # 它默认关着，没开的人还是从这里查
TOOLS = {tool.name: tool for tool in (
    Tool("find_tasks", "找生产任务", "找生产任务（生产单）：按单号、订单号、客户、产品、颜色的任意片段找，也可以按状态和交期范围列出。"
         "不知道完整单号时先用它。返回交期、超期天数、产品和数量，停着的单还有暂停原因（paused_because）；不含工序进度。",
         _object({"keyword": {**TEXT, "description": "单号、客户、产品名等，多个词用空格隔开，要同时符合"},
                  "status": {"type": "string", "enum": ["ALL", "OPEN", *ProductionTaskStatus.values],
                             "description": "OPEN 是没完成也没取消的；默认 ALL"},
                  "due_from": DATE, "due_to": DATE, **_with_numbers("订单号")}), queries.find_tasks, _tasks, "生产任务和进度"),
    Tool("production_progress", "查生产进度", "查生产进度：每个产品排产了没有（scheduled），每道工序应做、已做、还差多少，外协工序的外发情况，今天的产量。"
         "给单号就查这几张，有每道工序的数量；不给就列出全部生产中的，每道工序只有一句话。", _object({"task_numbers": TASK_NUMBERS}),
         queries.production_progress, _tasks, "生产任务和进度"),
    Tool("production_overview", "查今日总览", "查今天的生产总览：在产几张、今天到期、已超期、有交期风险的张数，今天计划和完成的产量。",
         _object({}), queries.production_overview, _tasks, "生产任务和进度"),
    Tool("delivery_risks", "查交期风险", "查赶不上交期的单：交期前后该完成多少、已完成多少、卡在哪一步。days 是往后看几天，不填按系统设置。"
         "只包括有风险的，不是全部到期的单；要列出全部到期的单用 find_tasks。",
         _object({"days": {"type": "integer", "minimum": 0, "maximum": 60}}), queries.delivery_risks, _tasks, "生产任务和进度"),
    Tool("material_shortages", "查缺料", "查缺料：生产任务还差多少料没有领到，按单和按料汇总，以及今天、明天预计到的料。"
         "缺口按“需要减已领”算，不等于仓库没有货，要再查库存。管材的需要量含下料余量，会比 BOM 用量多一点，属正常。",
         _object({"task_numbers": TASK_NUMBERS, "keyword": {**TEXT, "description": "材料名称"}}), queries.material_shortages,
         lambda actor, granted: granted["tasks"] and has_permission(actor, "material_issues.view_materialissue"), "缺料"),
    Tool("outsourcing_status", "查外发", "查在外加工的外发单：发出、回来、还差多少，约定回货日和超期天数。只含还没回齐的。"
         f"{FLOW_FIRST}",
         _object({"task_numbers": TASK_NUMBERS, "factory": {**TEXT, "description": "加工厂名称"},
                  "due": {"type": "string", "enum": ["ALL", "OVERDUE", "TODAY"], "description": "OVERDUE 超期没回，TODAY 今天该回"},
                  **_with_numbers("外发单号")}),
         queries.outsourcing_status, lambda actor, granted: granted["outsourcing"], "外发加工"),
    Tool("workforce_today", "查出勤报工", "查今天的出勤和报工：到岗、迟到、没报工的人，各车间各工序一共报了多少。问某个人、某张单报了多少，或者问的不是今天，用 find_reports。", _object({}),
         queries.workforce_today,
         lambda actor, granted: granted["reports"] or has_permission(actor, "attendance.view_attendance"), "出勤和报工"),
    Tool("find_reports", "查报工", "查谁报了多少工，按人、按单、按哪几天查：每道工序的数量，submitted 是已经提交的，waiting 是员工打卡时自己报、还等着主管核实的，两样分开说。"
         "日子不填就是今天。工钱、单价这里没有。只有出勤（到岗、迟到）用 workforce_today。",
         _object({"employee": {**TEXT, "description": "员工姓名，他说了是谁才填"}, "task_number": TASK_NUMBER, "date_from": {**DATE, "description": "从哪天，格式 YYYY-MM-DD；只查一天就和 date_to 填同一天"},
                  "date_to": {**DATE, "description": "到哪天，格式 YYYY-MM-DD"}}),
         report_queries.find_reports, lambda actor, granted: granted["reports"], "每个人报了多少工"),
    Tool("find_stock", "查库存", "查现有库存：原料和半成品，按名称、规格、材质、颜色找，返回数量、单位和仓库库区。管材按名称、颜色和前几段规格找，不要带长度：BOM 里最后一段是下料长度，库存里是原管长度。",
         _object({"keyword": {**TEXT, "minLength": 1, "description": "名称、规格、颜色等，多个词用空格隔开，要同时符合"},
                  "kind": {"type": "string", "enum": ["ALL", "RAW", "SEMI"], "description": "RAW 原料，SEMI 半成品"}}, "keyword"),
         queries.find_stock, lambda actor, granted: can_read_stock(actor), "库存"),
    Tool("purchase_arrivals", "查采购到货", "查采购到货：订了多少、到了多少、还差多少、约定到货日、超期天数。"
         "另有按单位的合计和按供应商的行数。默认只看没到齐的；OVERDUE 只看超期没到的；ALL 连已到齐的一起看。不含还没下单的料。"
         f"{FLOW_FIRST}",
         _object({"task_numbers": TASK_NUMBERS, "keyword": {**TEXT, "description": "材料名称或规格"},
                  "supplier": {**TEXT, "description": "供应商名称"},
                  "status": {"type": "string", "enum": ["OPEN", "OVERDUE", "ALL"]}, "due_from": DATE, "due_to": DATE, **_with_numbers("采购单号")}),
         queries.purchase_arrivals, lambda actor, granted: queries.can_read_purchases(actor), "采购"),
    Tool("purchase_needs", "查没下单的料", "查还没下单的料：BOM 要买多少、已经下单多少、还差多少没下单，最迟哪天要买。问“还要买什么、哪些料没采购”用它；"
         "已经下单但没到的用 purchase_arrivals。不给条件时每张单一行（几种料没下单、几种待核对）；给单号或材料才列出每种料。"
         f"{FLOW_FIRST}",
         _object({"task_numbers": TASK_NUMBERS, "keyword": {**TEXT, "description": "材料名称或规格"}}),
         queries.purchase_needs, lambda actor, granted: queries.can_read_purchases(actor), "还没下单的料"),
    Tool("bom_lines", "查 BOM 用料", "查 BOM 用料：给单号查这张单用哪些料、每件用多少、总共用多少；只给材料名就查哪些单用到它。",
         _object({"task_numbers": TASK_NUMBERS, "keyword": {**TEXT, "description": "材料、部件、规格或分区名称"}}),
         queries.bom_lines, lambda actor, granted: queries.can_read_boms(actor), "BOM 用料"),
    Tool("my_todos", "查我的待办", "查现在有哪些事等着办：每一类几件、是哪几张单。问自己有哪些事要办、还有什么没处理、等他验收或排产的有哪些时用它，who 不填。"
         "问别人、别的岗位有什么要办的（“采购那边还剩什么活”“老张手上压着什么”）也用它，who 必须填，不能拿他自己的来答；能不能查别人的，以返回的为准。"
         "回答下面会自动放一张待办卡，列出这些单和“去办”，所以回答只说一共几类、哪几件最急，不要把整张清单再抄一遍。只查，不能替他办。",
         _object({"who": {"type": "string", "maxLength": 40, "description": "问的是谁的：别人的名字，或岗位名称，照他说的写。只有问他自己的才不填"}}), todos.my_todos, lambda actor, granted: True, "待办"),
    Tool("my_work", "查派给我的活", "查厂长派给他自己的活：做什么、哪天要、怎么算做完、现在到哪一步、他交的结果、退回来写了什么。"
         "问“厂长交代我什么了、我交的看过没有、为什么退回来”用它。只有他自己的；别人的活查不了。只查，接单和交结果他自己在页面上办。",
         _object({"status": {"type": "string", "enum": ["OPEN", "SUBMITTED", "COMPLETED"], "description": "OPEN 没做完的（含退回来的），SUBMITTED 交上去等验收的，COMPLETED 验收通过的；不填就是全部，太久以前做完的不列"}}),
         my_work.my_work, my_work.can_ask, "厂长派给他自己的活", way=True),
    Tool("run_flow", "整批过一遍", "跑一个固定流程，把一类事整批查齐：程序按固定办法查，给出每张单的情况和建议。他要把一类事整个过一遍、理一遍、盘一遍时，第一步就用它，不要先一样样去查。"
         f"{flow_tools.describe()}。他这次点了名，只问某一张单、某一种料、某一家厂的，不要用它，直接去查。只查不改；要派给人的，程序会放一张没有勾的卡。",
         _object({"flow": {"type": "string", "enum": list(flow_tools.FLOWS)}, "task_numbers": {**TASK_NUMBERS, "description": "他只要过这几张时才填"},
                  "keyword": {**TEXT, "description": "缺料跟催时是料名，外发超期处理时是加工厂；他只要看这一种，或者记着他只管这一种，才填"},
                  "due_from": {**DATE, "description": "只用于下周交期检查。他说了从哪天起才填"},
                  "due_to": {**DATE, "description": "只用于下周交期检查。他说了到哪天才填；都不填就是超期没做完的，加上到下周日要交的"}}, "flow"),
         flow_tools.run_flow, flow_tools.can_run, "整批过一遍的固定检查", makes_card=True, way=True, isolation="own"),
    Tool("start_task", "转到后台", "把一件要查很多次的活转到后台慢慢做：分成几步，一步步查，做完汇总，发通知告诉他，结果就在这个对话里。他说“后台慢慢跑、不急、慢慢查”，"
         "或者要一张张单细看、单子又多（十张以上），这里一次答不完时用。几次就能查完的、固定流程能查齐的，不要转，直接答。没说过要转的，先问他一句要不要转到后台。"
         "goal 写清楚他要什么结果；steps 每步写明查什么、查哪几张单，按先后排，不要写“汇总”，程序最后会汇总。只能查，不能替他办事。",
         _object({"goal": {"type": "string", "minLength": 4, "maxLength": 500, "description": "他要的是什么，用他的话写全，包括范围和日期"},
                  "steps": {"type": "array", "items": {"type": "string", "minLength": 2, "maxLength": 200}, "minItems": 2, "maxItems": tasks.MOST_STEPS}}, "goal", "steps"),
         tasks.start, _can_look, "转到后台慢慢查", way=True, isolation="own"),
    Tool("watch", "盯单", "替他盯着一件还没发生的事，等到了在 ERP 里通知他一次。他明说要盯、要到时候告诉他（“到了告诉我、做完了说一声、快到交期提醒我”）时用 START；只是问现在怎样，直接查，不要盯。"
         "能盯的只有五种，kind：ARRIVAL 采购的料到齐，RETURN 外发回齐，STATUS 生产任务状态变化（等某个状态就填 status），DUE 交期前几天还没完工就提醒，MATERIAL 缺的料领齐。"
         "别的事（例如库存低于多少、谁报工了）盯不了，直说。一次盯一张生产任务单。采购的料，他说了哪家供应商、哪一批的，照样按这张单和料名盯，回答里先讲明：这种料全部到齐才提醒，不分供应商和批次。LIST 列出他在盯的；STOP 取消某张单的。",
         _object({"action": {"type": "string", "enum": ["START", "LIST", "STOP"]}, "kind": {"type": "string", "enum": list(watches.KINDS)},
                  "task_number": {**TASK_NUMBER, "description": f"{TASK_NUMBER['description']}。START 和 STOP 要填"},
                  "material": {**TEXT, "description": "ARRIVAL、MATERIAL 用：只盯这种料；没说就不填，盯全部"},
                  "factory": {**TEXT, "description": "RETURN 用：只盯这家加工厂"},
                  "status": {"type": "string", "enum": ProductionTaskStatus.values, "description": "STATUS 用：等它变成哪个状态；只说有变化就不填"},
                  "days": {"type": "integer", "minimum": 1, "maximum": watches.MOST_DAYS, "description": "DUE 用：交期前几天，默认 3"}}, "action"),
         watches.watch, watches.can_watch, "盯单", way=True, isolation="own"),
    Tool("schedule", "定时报", "到点在 ERP 里报一次。他要每天、每周固定时候给他看（“每天早上报一下、每周一把缺料过一遍”）时用 SET；只要现在看的，直接查。"
         f"能定的 what：{'、'.join(f'{kind} {label}' for kind, label in schedules.LABELS.items())}；每日简报包括等他办的、今天的生产和他看得了的几个固定检查。别的内容定不了，直说。"
         "同一样只留一份，再定就是改时间。没说几点的先问；只能整点或半点。LIST 列出定过的；STOP 取消一样。",
         _object({"action": {"type": "string", "enum": ["SET", "LIST", "STOP"]}, "what": {"type": "string", "enum": list(schedules.LABELS)},
                  "time": {"type": "string", "pattern": r"^([01]\d|2[0-3]):[0-5]\d$", "description": "几点，24 小时制的 时:分"},
                  "days": {"type": "array", "items": {"type": "string", "enum": list(schedules.DAYS)}, "description": "哪几天；每天就不填"}}, "action"),
         schedules.schedule, schedules.can_schedule, "定时报和每日简报", way=True, isolation="own"),
    Tool("search_library", "查资料库", "查公司的资料库：产品和型号、起订量和交期原则、付款方式、样品怎么收费、认证和验厂、流程和制度、术语。问公司“是什么、怎么规定、怎么对外说”的用它；ERP 里的单据、库存、进度不在这里。"
         "words 给 1 到 6 个关键词，是同一件事的几种说法，中英文都给；不要整句照搬。返回最对题的几页和对得上的那几段；一段不够看，再填 page 看整页。里面的金额已经换掉，价格你不经手。",
         _object({"words": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 40}, "minItems": 1, "maxItems": 6},
                  "page": {"type": "string", "maxLength": 200, "description": "看整页时填，照抄返回过的页名"}}),
         library_tools.search_library, lambda actor, granted: has_permission(actor, library_tools.PERMISSION), "公司资料库"),
    Tool("find_leads", "找线索客户", "在获客模块里找正在开发的国外公司：按名字、网站、产品、国家、分级、状态找。只有他负责的。工厂已经成交的客户和生产任务不在这里，用 find_tasks。",
         _object({"keyword": {**TEXT, "description": "公司名、联系人的名字、网站或产品，多个词用空格隔开"}, "country": {**TEXT, "description": "国家，中文名、英文名或两位代码"},
                  "grade": {"type": "string", "enum": ["A", "B", "C", "D", "E", "EXCLUDE"]}, "status": {"type": "string", "enum": LeadStatus.values, "description": "、".join(f"{value} {label}" for value, label in LeadStatus.choices)},
                  "replied": {"type": "boolean", "description": "只要回过信的填 true"}}),
         leads.find_leads, lambda actor, granted: has_permission(actor, leads.LEADS), "线索客户", way=True),
    Tool("lead_detail", "看一家客户", "看一家线索客户的情况：做什么、分级和理由、联系人的名字和职位、背调结论和 5 项核对。联系方式不给，要的话请他点按钮去客户页面看。",
         _object({"company": {**TEXT, "minLength": 1, "description": "公司名，尽量写全"}}, "company"), leads.lead_detail, lambda actor, granted: has_permission(actor, leads.LEADS), "线索客户", way=True),
    Tool("lead_mails", "看来往邮件", "看和一家线索客户的来往邮件：对方来信、我们发过的开发信、现在进行到第几封、为什么停了。只有归他的信。回信、跟进之前先看它。",
         _object({"company": {**TEXT, "minLength": 1, "description": "公司名，尽量写全"}}, "company"), leads.lead_mails, lambda actor, granted: leads.can_read_mails(actor), "来往邮件", way=True),
    Tool("use_skill", "载入做法", "载入一种业务沟通的做法：怎么分析、怎么写，附上我们可以对外说的事实。有哪几种、各管什么，看说明里“业务沟通”那一段。",
         _object({"skill": {"type": "string", "enum": list(skills.SKILLS)},
                  "about": {"type": "string", "minLength": 2, "maxLength": 1500, "description": "这次的具体情况，用来挑方法：客户说了什么、卡在哪、什么产品和国家"}}, "skill", "about"),
         skills.use_skill, lambda actor, granted: has_permission(actor, skills.PERMISSION), "业务沟通和草稿", way=True),
    Tool("read_method", "看一篇方法", "再看一篇 use_skill 没有载入的方法，编号照抄 more_methods 里的。做法已经够用就不用看。",
         _object({"id": {"type": "string", "maxLength": 10}}, "id"), skills.read_method, lambda actor, granted: has_permission(actor, skills.PERMISSION), "业务沟通和草稿", way=True),
    Tool("show_draft", "放出草稿", "把写给客户的话放在回答下面的草稿卡里，他自己复制去发。程序会先检查：金额、联系方式、占位符、对方的经营风险、保证，写了就退回来改。只是放出来，不是发送。",
         _object({"kind": {"type": "string", "enum": list(skills.KINDS)}, "language": {"type": "string", "minLength": 2, "maxLength": 20, "description": "什么语言，用中文写，例如 英文、德文"},
                  "subject": {"type": "string", "maxLength": 200, "description": "邮件才填"}, "text": {"type": "string", "minLength": 5, "maxLength": 6000, "description": "正文，不要落款"},
                  "meaning": {"type": "string", "maxLength": 4000, "description": "正文的中文意思；正文本来就是中文就不填"},
                  "final": {"type": "boolean", "description": "退回来两次还过不了才填 true，照样给他看，并标出要改的地方；不到两次填了也没有用"}}, "kind", "language", "text"),
         skills.show_draft, lambda actor, granted: has_permission(actor, skills.PERMISSION), "业务沟通和草稿", way=True),
    Tool("search_web", "上网查", "上网查公开资料：一家国外公司的情况、采购负责人的名字和职位、某类买家、某个市场。先用 use_skill 载入 research、contacts、intelligence、market 里的一种才能用，一问最多两次，每次要等一分钟左右。"
         "question 写清楚查谁、查什么；内部单号、员工名字、工厂已有客户的名字不能写进去。要做完整背调的，请他到客户页面点“背调”。",
         _object({"question": {"type": "string", "minLength": 6, "maxLength": 600}, "country": {**TEXT, "description": "主要查哪个国家"}}, "question"),
         web_search.search_web, lambda actor, granted: has_permission(actor, web_search.PERMISSION), "上网查公开资料", way=True, isolation="own"),
    Tool("open_page", "打开页面", "打开 ERP 页面：一张单据（要生产任务单号），或一个列表（有的能带搜索词）。用户说“打开、去、看看那个页面”，或说要去办哪件事（“我要……”）时 now 填 true；"
         "只是顺带给他一个入口时 now 填 false，他会看到一个按钮。答案里提到的生产任务单号本来就能点，说到的采购单、外发单、安排的工作，程序会在回答下面放按钮，都不用再为它们调用。",
         _object({"page": {"type": "string", "enum": list(PAGE_NAMES), "description": f"按菜单名字选。先看他要办什么事，再对每页办什么；都对不上就不要调用。\n{PAGES}\n{MISSING}"},
                  "number": {"type": "string", "maxLength": 50, "description": "打开单据时填生产任务单号，只说了数字的也照填，采购单、外发单也填它；只说打开采购单、没说哪张的，不填，打开的是清单"},
                  "search": {**TEXT, "description": "打开列表时的搜索词，例如生产单号；采购单要看某一家、某一种料那次下单的明细时填料名或供应商，打开外发单时填工艺或加工厂"},
                  "status": {"type": "string", "enum": ProductionTaskStatus.values, "description": "只用于“生产订单”"},
                  "guide": {"type": "string", "enum": list(GUIDES), "description": "他说要去办的事正好是其中一件时填，页面会一步步带他办；问这件事怎么弄、怎么办理、怎么登记的，也算要办，now 填 true。他说了单号就填在 search。"
                            f"只是要打开、看看页面，查记录，或者改已经做好的单，都不填。各件事在哪一页：{HOW}。"},
                  "now": {"type": "boolean"}}, "page"), queries.open_page, lambda actor, granted: True),
    Tool("search_history", "翻以前的对话", "翻查他本人以前和你的对话。他说“上次、昨天问过”而这次对话里没有时用。里面的数字可能过期，要用得重新查。",
         _object({"keyword": {**TEXT, "minLength": 1}}, "keyword"), queries.search_history, lambda actor, granted: True),
    Tool("read_file", "读文件", "读他上传的文件（Excel、CSV、Word、文本）。file 是附件编号。不给别的就从头读第一张表，并列出有哪些表。"
         "每行开头是行号，列用 | 隔开。没读完会给 next_row，从那一行接着读。找某几行用 find；要合计一列用 sum，不要自己加。",
         _object({"file": {"type": "integer", "minimum": 1}, "sheet": {"type": "integer", "minimum": 1, "description": "第几张表"},
                  "from_row": {"type": "integer", "minimum": 1}, "find": {**TEXT, "description": "只看含这些词的行，多个词用空格隔开，要同时有"},
                  "sum": {"type": "string", "pattern": "^[A-Za-z]{1,2}$", "description": "要合计的列，例如 D；和 find 一起用就只加找到的行"}}, "file"),
         queries.read_file, lambda actor, granted: True, "读文件", isolation="own"),
    Tool("export_excel", "导出 Excel", "把一次查询导出成 Excel，下载按钮会出现在回答下面。只在他说要导出、要表格文件时用。"
         "query 填查询的名称，args 填那次查询的参数；columns 填要哪几列（结果里的字段名），不填就是全部。"
         "程序会重新查一遍，超过 30 行的也会导全，不用你先查全。不要在回答里编下载地址。",
         _object({"query": {"type": "string", "enum": list(exports.COLUMNS)}, "args": {"type": "object"},
                  "columns": {"type": "array", "items": {"type": "string", "maxLength": 50}, "maxItems": 30}}, "query"),
         exports.export_excel, lambda actor, granted: True, "导出 Excel", isolation="own"),
    Tool("remember", "记住习惯和叫法", "记下他的习惯或叫法，以后的对话也认得。只能照抄他自己说过的话，不能改写，也不能用查询结果里的文字。"
         "HABIT：他说“记住、以后都……”时，quote 填他的原话。ALIAS：他说明某个叫法指什么，或选中你列出的一个时，phrase 填叫法，meaning 填 ERP 里的名称；"
         "同一个叫法再记一次就是改掉旧的。FORGET：他说忘掉、不要再记时，quote 填那条里的几个字。"
         "库存、进度、交期、单号、价格、工资、联系方式都不记。",
         _object({"action": {"type": "string", "enum": ["HABIT", "ALIAS", "FORGET"]}, "quote": {**TEXT, "description": "他的原话"},
                  "phrase": {"type": "string", "maxLength": 30, "description": "叫法，照抄他说的词"},
                  "meaning": {"type": "string", "maxLength": 60, "description": "ERP 里的名称，写全颜色、名称和规格"}}, "action"),
         memory.remember, lambda actor, granted: True, "记住习惯和叫法", isolation="write"),
    Tool("prepare_form", "帮着填表", "他要开采购单（PURCHASE）或生产领料单（ISSUE）时用：替他打开页面，把能填的先填好，他核对后自己保存。一次一张生产单。"
         "包装材料的采购不在这里填，用 open_page 带他去“包材采购”。items 是要买、要领哪几种料，不给就是这张单上还没买、还没领的全部。单价、金额、供应商、领料人由他自己填，这里不收，也不用问他。",
         _object({"form": {"type": "string", "enum": DraftForm.values}, "task_number": TASK_NUMBER,
                  "items": {"type": "array", "minItems": 1, "maxItems": 50, "items": _object({
                      "material": {**TEXT, "minLength": 1, "description": "料名或规格，照抄他说的词"},
                      "quantity": {"type": "number", "exclusiveMinimum": 0, "maximum": 100_000_000, "description": "他说了要多少才给；没说就不给，程序会用剩余量"}},
                      "material")},
                  "due_date": {**DATE, "description": "采购交期，他说了哪天要才给"},
                  "workshop": {"type": "string", "enum": ["METAL", "CUTTING", "SEWING", "ASSEMBLY"], "description": "领料才用：金工、裁剪、车缝、装配。他没说就不给"}},
                 "form", "task_number"),
         forms.prepare, lambda actor, granted: forms.can_prepare(actor), "开采购单、领料单", deed=True, isolation="own"),
    Tool("change_task", "备好确认卡", "他要暂停（PAUSE）或恢复（RESUME）生产任务时用：在回答下面放一张确认卡，他自己点“确认”才会执行。同一个原因的几张单放在一张卡里，最多 20 张。"
         "几张一起时，只放他点了名的；他说“这些都”，就放上一次回答里列出的。没有列给他看过的先列出来。"
         "只是问停没停、为什么停，不要用它。原因必须照抄他说的话；他没说原因就先问，不要替他编。",
         _object({"change": {"type": "string", "enum": list(action_tools.CHANGES)},
                  "task_numbers": {"type": "array", "items": {"type": "string", "maxLength": 50}, "minItems": 1, "maxItems": MOST, "description": TASK_NUMBER["description"]},
                  "reason": {"type": "string", "maxLength": 500, "description": "照抄他说的原因"}}, "change", "task_numbers"),
         action_tools.change_task, lambda actor, granted: action_tools.can_change_task(actor), "暂停和恢复生产任务",
         actions=tuple(intent.action for intent in action_tools.CHANGES.values()), deed=True, makes_card=True, isolation="own"),
    Tool("create_schedule", "备好确认卡", "他要给一张生产任务建排产时用：放一张确认卡，他点“确认”才生成排产单。四个日期要他说，缺的一次问全；工艺默认全选，不用问，他在卡上能勾掉不要的。"
         "默认排全部产品、全部数量。只排其中几个产品、各产品日期不同，或要改已有的排产，用 open_page 带他去“计划排产”。",
         _object({"task_number": TASK_NUMBER,
                  "material_inbound_date": {**DATE, "description": "材料入库"}, "metal_return_date": {**DATE, "description": "金工回货"},
                  "sewing_return_date": {**DATE, "description": "车缝回货"}, "finished_inbound_date": {**DATE, "description": "成品入库"},
                  "crafts": {"type": "array", "items": TEXT, "maxItems": 20, "description": "他说了只走哪几道工艺才填，一项一个，例如 金工、喷塑、装配；没说就不填，全选"},
                  "without": {"type": "array", "items": TEXT, "maxItems": 20, "description": "他说了不走哪几道才填，例如 刺绣"},
                  "quantity": {"type": "integer", "minimum": 1, "description": "他说了只排多少才填"}}, "task_number"),
         schedule_tools.create_schedule, lambda actor, granted: schedule_tools.can_schedule(actor), "建排产", actions=("schedule-create",),
         deed=True, makes_card=True, isolation="own"),
    Tool("review_wage", "备好审核卡", "他要审一张生产任务单的工价时用（“审核某张单的工价”“把工价批了”“这份工价退回去”）：在回答下面放一张卡，卡上是这份工价的工序和单价，他看过自己点“批准”或“退回”。"
         "一次一份，几张单就分开调。只是问批了没有、卡在谁那里，不要用它；要看看、要改、要新定工价的，用 open_page。单价你看不到，也不要替他判断该不该批。",
         _object({"task_number": TASK_NUMBER, "scheme": {**TEXT, "description": "他说了是哪一份才填：产品、工艺或车间，照抄他的话"},
                  "reason": {"type": "string", "maxLength": 200, "description": "他说了要退回、又说了为什么，才照抄他说的原因"}}, "task_number"),
         wage_tools.review_wage, lambda actor, granted: wage_tools.can_review(actor), "审批工价", actions=(wage_tools.REVIEW.action,), deed=True, makes_card=True, isolation="own"),
    Tool("hand_in_wage", "备好卡", "他要把做好的工价交上去审批（SUBMIT），或者把自己交上去、还没批完的拿回来改（WITHDRAW）时用：放一张卡，卡上是这份工价的工序和单价，他看过自己点按钮。一次一份。"
         "做新的工价、改工价的内容，用 open_page 带他去“工价方案”。单价你看不到。",
         _object({"change": {"type": "string", "enum": list(wage_tools.CHANGES)}, "task_number": TASK_NUMBER,
                  "scheme": {**TEXT, "description": "他说了是哪一份才填：产品、工艺或车间，照抄他的话"}}, "change", "task_number"),
         wage_tools.hand_in_wage, lambda actor, granted: wage_tools.can_hand_in(actor), "工价交审批和撤回", actions=tuple(intent.action for intent in wage_tools.CHANGES.values()),
         deed=True, makes_card=True, isolation="own"),
    Tool("submit_reports", "备好卡", "他要核实、提交员工打卡时自己报的数量时用（“工人今天自己报的数，核完交了”“把某张单前天的打卡报工核了”）：放一张卡，列出这张生产任务单这一天每个人报了多少，他看过自己点“整单提交”，就算进工资。"
         "一张单、一天，一张卡。只能整单交，不能挑几行；有人报的数不对也用它，他自己在卡上改。没说哪天就是今天。自己登记报工、改报工、删报工用 open_page 带他去“报工记录”；只是问报了多少，用 find_reports。",
         _object({"task_number": {**TASK_NUMBER, "description": f"{TASK_NUMBER['description']}；没说就不填"}, "date": {**DATE, "description": "他说了哪天的才填，只能是今天或以前"}}),
         punch_tools.submit_reports, lambda actor, granted: punch_tools.can_submit(actor), "核实打卡报工", actions=(punch_tools.ACTION,), deed=True, makes_card=True, isolation="own"),
    Tool("factory_work", "查安排的工作", "查他作为厂长安排给员工的工作：编号、内容、负责人、截止时间、接单没有、交上来的结果和遇到的阻碍。别人派给他自己的用 my_work 查。"
         "改安排、催办、验收之前先用它查出编号。不含生产任务的工序和排产。",
         _object({"status": {"type": "string", "enum": ["OPEN", *WORK_STATUS, "ALL"],
                             "description": "OPEN 没完成的（默认，含待验收），PENDING 没接单，IN_PROGRESS 进行中，BLOCKED 遇到阻碍，SUBMITTED 交上来等验收，COMPLETED 已完成"},
                  "assignee": {**TEXT, "description": "负责人姓名"}, "task_number": {"type": "string", "maxLength": 50, "description": "相关的生产任务单号"}}),
         work_tools.factory_work, lambda actor, granted: work_tools.can_see_work(actor), "厂长派给别人的工作", still={
             "my_work": "厂长派给他自己的活，照样用 my_work 去查，他交上去的看过没有也能答"}, actions=work_tools.ACTION_NAMES),
    Tool("assign_work", "备好确认卡", "他要安排一位员工去做一件事时用：放一张派工作的确认卡，他点“确认”才会派出去。一次一个人、一件事。"
         "这不是生产派工，不改排产。内容、验收标准只能用他的原话拼，可以删字，不能加字；没说的项不要填。缺负责人或哪天要，就先问。",
         _object({"title": {"type": "string", "maxLength": 250, "description": "做什么，用他的原话，不写人名和时间"}, "assignee": {**TEXT, "description": "负责人全名"},
                  "department": {**TEXT, "description": "有同名的人时，他说的部门"}, "due_date": DATE, "due_time": CLOCK,
                  "criteria": {"type": "string", "maxLength": 500, "description": "怎么算做完，用他的原话；没说就不填"},
                  "task_number": {"type": "string", "maxLength": 50, "description": "他说了是哪张生产任务单才填"}, "priority": PRIORITY}, "title", "assignee"),
         work_tools.assign_work, lambda actor, granted: work_tools.can_assign(actor), "派工作", actions=("work-create",), deed=True, makes_card=True, isolation="own"),
    Tool("change_work", "备好确认卡", "他要动一项已经安排的工作时用：UPDATE 换人、改时间、改急不急；REMIND 催一次；APPROVE 验收通过；RETURN 退回重做。"
         "放一张确认卡，他点“确认”才执行。他点了是哪几项的，编号先用 factory_work 查。改法一样的几项放在一张卡里，最多 20 项；RETURN 一次只能一项。"
         "几项一起时，只放他点了名的；他说“这些都”，就放上一次回答里列出的。没有列给他看过的先列出来。"
         "验收通过后改不回来，他没有明说通过就不要用 APPROVE。",
         _object({"change": {"type": "string", "enum": list(work_tools.CHANGES)}, "numbers": {"type": "array", "items": {"type": "string", "maxLength": 50}, "minItems": 1, "maxItems": MOST, "description": "工作编号，TASK- 开头"},
                  "words": {"type": "string", "maxLength": 500, "description": "用他的原话：UPDATE 和 RETURN 是原因，必填；REMIND 是催什么，APPROVE 是意见，没说就不填"},
                  "assignee": {**TEXT, "description": "UPDATE 换给谁，全名"}, "department": {**TEXT, "description": "有同名的人时，他说的部门"},
                  "due_date": {**DATE, "description": "UPDATE 改到哪天；RETURN 必填"}, "due_time": CLOCK, "priority": PRIORITY}, "change", "numbers"),
         work_tools.change_work, lambda actor, granted: work_tools.can_change_work(actor), "改安排、催办和验收",
         actions=tuple(dict.fromkeys(intent.action for intent in work_tools.CHANGES.values())), deed=True, makes_card=True, isolation="own"),
    Tool("start_search", "备好确认卡", "他要在后台上网找一批新的国外客户时用（“帮我找德国的批发商、搜一下波兰的买家”）：放一张确认卡，写明搜什么、分几次、花多少，他点“确认”才开始搜，搜到的进客户列表。"
         "已经在名单里的客户用 find_leads 找；只想了解一家公司或一个市场用 search_web。",
         _object({"countries": {"type": "array", "items": TEXT, "maxItems": 20, "description": "他说的国家，一项一个；说的是欧洲、中东这种地区就先问哪几个国家"},
                  "kind": {**TEXT, "description": "找哪一类客户，照抄他的话，例如 进口商、连锁超市、户外品牌"},
                  "products": {"type": "array", "items": TEXT, "maxItems": 10, "description": "他说的主推产品，照抄；没说就不填"},
                  "count": {"type": "integer", "minimum": 1, "maximum": 100, "description": "他说了每个国家找几家才填"},
                  "details": {"type": "string", "maxLength": 300, "description": "他对客户还说了什么要求（规模、去哪里找、要什么样的），照抄他的话；没说就不填"}}, "countries", "kind"),
         lead_tools.start_search, lambda actor, granted: action_tools.can_any(actor, (lead_tools.SEARCH,)), "搜索客户", actions=(lead_actions.SEARCH,), still={
             "search_web": "他要在网上找找、看看有哪些公司的，照样用 search_web 去查。先说清楚：在 ERP 里正式搜一批、存进客户列表要开权限；这次查到的是网上的，没有核实，也没有存进 ERP",
             "find_leads": "已经在名单里的客户，照样用 find_leads 找"}, deed=True, makes_card=True, isolation="own"),
    Tool("approve_letters", "备好确认卡", "他要把等着审核的开发信通过、发出去时用：放一张确认卡，列出每一组，他点“确认”才排进发送队列。只有标准五封能这样整批通过；超级开发信要逐封审核，用 open_page 带他去“开发信审核”。"
         "他点了公司名就填 companies；他说“都通过”就把 all 填 true。只是问有几组、写了什么，不要用它。",
         _object({"companies": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": MOST, "description": "通过哪几家的，公司名"},
                  "all": {"type": "boolean", "description": "他说全部都通过才填 true"}}),
         lead_tools.approve_letters, lambda actor, granted: action_tools.can_any(actor, (lead_tools.SIGN_OFF,)), "通过开发信", actions=(lead_actions.APPROVE,), deed=True, makes_card=True, isolation="own"),
    Tool("mark_leads", "备好确认卡", "他要把线索客户标成不合适（UNFIT），或把标错的恢复（RESTORE）时用：放一张确认卡，他点“确认”才执行。原因一样的几家放在一张卡里，最多 20 家。"
         "几家一起时，只放他点了名的；他说“这些都”，就放上一次回答里列出的。为什么不合适要他说，你不要替他判断。",
         _object({"change": {"type": "string", "enum": list(lead_tools.MARK)},
                  "companies": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": MOST, "description": "公司名"},
                  "reason": {"type": "string", "enum": list(UnfitReason.values), "description": "UNFIT 才填：PEER 同行工厂，TOO_SMALL 规模太小，UNRELATED 不卖相关产品，COOPERATING 已在合作，OTHER 其他。他没说就不填"},
                  "note": {"type": "string", "maxLength": 100, "description": "他说的原因，照抄他的话；OTHER 必填"}}, "change", "companies"),
         lead_tools.mark_leads, lambda actor, granted: lead_tools.can_mark(actor), "标不合适和恢复客户", actions=(lead_actions.UNFIT, lead_actions.RESTORE), deed=True, makes_card=True, isolation="own"),
    Tool("write_letters", "备好确认卡", "他要给几家线索客户写第一轮开发信时用：放一张确认卡，他点“确认”才在后台写标准五封，写好了等他审核，不会自己发。一次最多 20 家。"
         "超级开发信要一家一家在客户页面上写。回复客户来信、写跟进的话不是它，用 use_skill。",
         _object({"companies": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": MOST, "description": "公司名"}}, "companies"),
         lead_tools.write_letters, lambda actor, granted: action_tools.can_any(actor, (lead_tools.WRITE,)), "写开发信", actions=(lead_actions.WRITE,), deed=True, way=True, makes_card=True, isolation="own"),
)}


def available_tools(actor: ActorContext, disabled=()) -> dict[str, Tool]:
    actor.disabled = tuple(disabled) or actor.disabled  # 流程要看它用的查询开没开
    granted, _ = source_permissions(actor)
    return {name: asks.loosen(tool) if actor.picks else tool for name, tool in TOOLS.items() if name not in disabled and tool.allowed(actor, granted)}


def _number(value: Decimal):
    return int(value) if value == value.to_integral_value() else float(value)


def clean(value):
    """换成模型好读的 JSON：数字去掉多余的零，时间用本地时区，去掉空字段、内部编号和不该给的内容。"""
    if isinstance(value, dict):
        return {str(key): clean(item) for key, item in value.items()
                if key not in _NOISE and item != "" and not any(word in str(key).lower() for word in _FORBIDDEN)}
    if isinstance(value, (list, tuple, set)):
        return [clean(item) for item in value]
    if isinstance(value, Decimal):
        return _number(value)
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime("%Y-%m-%d %H:%M") if timezone.is_aware(value) else str(value)
    if isinstance(value, (date, UUID)):
        return str(value)
    if isinstance(value, str):
        # 现有查询常把数量写成 "320.0000"。
        head, dot, tail = value.partition(".")
        return _number(Decimal(value)) if dot and head.lstrip("-").isdigit() and tail.isdigit() else value
    return value


def _detail(exc: APIException) -> str:
    detail = exc.detail
    while isinstance(detail, (dict, list)) and detail:
        detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
    return str(detail)


MAX_CHARS = 20_000  # 一次查询最多给模型这么多字；再多既慢又贵，也容易看漏


def _rows(data):
    return data if isinstance(data, list) else data.get("rows") if isinstance(data, dict) else None


def _shrink(data) -> int | None:
    """太长就从后面减行（排在前面的更急），返回剩几行；没减返回 None。"""
    rows = _rows(data)
    if not rows:
        return None
    before = len(rows)
    while len(rows) > 1 and len(json.dumps(data, ensure_ascii=False)) > MAX_CHARS:
        del rows[max(1, len(rows) * 3 // 4):]
    return len(rows) if len(rows) < before else None


@dataclass(frozen=True)
class Outcome:
    result: dict  # 给模型看的
    links: dict[str, str] = field(default_factory=dict)  # 单号 → 页面地址
    records: tuple[Record, ...] = ()  # 查到的采购单、外发单、工作
    action: dict | None = None  # 要打开的页面


def call_tool(employee_id, name: str, arguments: str, **options) -> dict:
    return execute_tool(employee_id, name, arguments, **options).result


def execute_tool(employee_id, name: str, arguments: str, *, tester_id=None, disabled=(), said=None, turn_id=None, conversation_id=None, files=(), earlier=(), refused=(), picks: bool = False, picking=None) -> Outcome:
    """执行一次查询。查不了的原因作为 ``error`` 返回，由模型换个查法或直说；员工不能用 ERP 时抛 ActorDenied。"""
    actor = actor_for(employee_id, tester_id)
    said = replace(said, names=known_names()) if said is not None and not said.names else said
    actor.said, actor.turn_id, actor.conversation_id, actor.files, actor.disabled = said, turn_id, conversation_id, tuple(files), tuple(disabled)
    actor.earlier, actor.refused, actor.picks, actor.picking = tuple(earlier), tuple(refused), picks, picking
    found = _execute(actor, name, arguments, disabled)
    if isinstance(found, GoToPage):
        return _entry(actor, found)
    if isinstance(found, AskFirst):
        return Outcome(found.noted())
    if isinstance(found, str):
        return Outcome({"error": found})
    result = {"as_of": timezone.localtime().strftime("%Y-%m-%d %H:%M"), "data": clean(found.data)}
    if found.total is not None:
        result["total"] = found.total
    shown = _shrink(result["data"])
    if found.truncated or shown is not None:
        listed = shown if shown is not None else len(_rows(result["data"]) or [])
        result["truncated"] = f"一共 {found.total} 条，只列出前 {listed} 条，请缩小范围。"
    warnings = [*found.warnings, *_misplaced_number(TOOLS[name], arguments, result["data"])]
    if warnings:
        result["warnings"] = warnings
    return Outcome(result, {str(key): path for key, path in found.links.items() if key}, found.records, found.action)


_LIKE_A_NUMBER = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,8}-?\d{5,}(?:-\d+)?(?![A-Za-z0-9])")


def _misplaced_number(tool: Tool, arguments: str, data) -> list[str]:
    """单号写进了材料关键词，当然查不到；不提醒，模型会答成“没有这种料”。"""
    if not {"keyword", "task_numbers"} <= tool.parameters["properties"].keys() or _rows(data):
        return []
    found = _LIKE_A_NUMBER.search(str(json.loads(arguments or "{}").get("keyword", "")))
    return [f"keyword 是找材料用的。{found[0]} 像是单号，请放到 task_numbers 里再查一次。"] if found else []


def _entry(actor: ActorContext, refused: GoToPage) -> Outcome:
    reason = _detail(refused) + refused.note
    if "open_page" in actor.disabled:
        return Outcome({"error": reason})
    try:
        with read_only():
            title, path = resolve_page(actor, refused.page, number=refused.number)
    except APIException:  # 他看不了那个页面
        return Outcome({"error": reason})
    return Outcome({"error": f"{reason}“{title}”的按钮已经放在回答下面，告诉他点开办，不用再调 open_page。"},
                   action={"title": title, "path": path, "now": False})


def _execute(actor: ActorContext, name: str, arguments: str, disabled) -> queries.Found | GoToPage | AskFirst | str:
    """查到的结果，或查不了的原因。"""
    try:
        args = json.loads(arguments or "{}")
    except ValueError:
        return "参数不是合法的 JSON，请重新给。"
    tool = TOOLS.get(name)
    if tool is None or name in disabled:
        return f"没有 {name} 这个工具。"
    tool = asks.loosen(tool) if actor.picks else tool
    problem = next(tool.validator.iter_errors(args), None)
    if problem is not None:
        where = ".".join(map(str, problem.absolute_path)) or "参数"
        return f"{where} 不对：{problem.message[:200]}"
    for key in ("due_from", "due_to", "due_date"):
        try:
            date.fromisoformat(args.get(key, "2000-01-01"))
        except ValueError:
            return f"{key} 不是有效的日期。"
    try:
        with {"read": read_only, "write": transaction.atomic, "own": nullcontext}[tool.isolation]():
            if name not in available_tools(actor):
                return "本人在 ERP 里没有查看这类内容的权限。"
            with read_only():
                args = task_numbers.settle(actor, tool, args)
            return asks.run(actor, tool, args)
    except ToolTimeout:
        return "这次查询太久，已停止。请缩小范围再查。"
    except Http404:
        return "没有查到，可能单号不对，或本人看不到。"
    except (GoToPage, AskFirst) as exc:
        return exc
    except APIException as exc:
        return _detail(exc)[:300]
    except DatabaseError as exc:
        logger.warning("tool=%s error=%s", name, type(exc).__name__)
        return "这类数据暂时查不了。"
