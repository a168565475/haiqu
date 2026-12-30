"""手机上做好的功能在这里登记：待办来源、工作台入口。登记的先后就是待办页分段、工作台入口的先后。"""
from functools import partial

from apps.access_control.module_operations import CUT_PIECE_PRINTING
from apps.outsourcing.tube_selectors import RETURN_PERMISSION, VIEW_PERMISSION
from apps.workshop_reporting.approval_cards import VIEW as VIEW_WAGES, takes_turns

from .. import todo, workbench
from . import outsourcing, wages, work


PRINTING, SEWING = outsourcing.CODES

for source in (
    todo.TodoSource("wages", "工价待批", "", wages.waiting_count, rows=wages.waiting_rows, target={"kind": "wage_approvals"}, board_rank=0),
    todo.TodoSource(
        "outsourcing.overdue", "超期没回", VIEW_PERMISSION, outsourcing.overdue_count, roles=outsourcing.ROLES,
        rows=outsourcing.overdue_rows, target={"kind": "outsourcing_list", "overdue": True}, board_rank=1),
    todo.TodoSource(
        "work.mine", "交给我的事", "", work.my_work_count, roles=outsourcing.ROLES, rows=work.my_work_rows, board_rank=3),
    todo.TodoSource(
        "outsourcing.due_this_week", "本周到期", VIEW_PERMISSION, outsourcing.due_this_week_count, roles=outsourcing.ROLES,
        rows=outsourcing.due_this_week_rows, target={"kind": "outsourcing_list"}, board_rank=2),
    # 入口上的数字：丝印、车缝各数各的，不上待办页，也不限岗位
    todo.TodoSource("outsourcing.overdue.printing", "超期没回", CUT_PIECE_PRINTING,
                    partial(outsourcing.overdue_count, codes=(PRINTING,)), board=False),
    todo.TodoSource("outsourcing.overdue.sewing", "超期没回", VIEW_PERMISSION,
                    partial(outsourcing.overdue_count, codes=(SEWING,)), board=False),
):
    todo.register(source)

workbench.register(workbench.Entry(
    "workshop.wages", "workshop", "工价审批", VIEW_WAGES, ("wages",), visible=takes_turns))
workbench.register(workbench.Entry(
    "outsourcing.printing", "outsourcing", "丝印", CUT_PIECE_PRINTING, ("outsourcing.overdue.printing",)))
# 仓管收车缝的货，但没有查看外发单的权限：也给他入口，走仓库那条路
workbench.register(workbench.Entry(
    "outsourcing.sewing", "outsourcing", "车缝", (VIEW_PERMISSION, RETURN_PERMISSION), ("outsourcing.overdue.sewing",),
    visible=lambda request: outsourcing.way_in(request, SEWING) is not None, scope=partial(outsourcing.way_in, code=SEWING)))
