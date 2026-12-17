"""WeCom owns the job, model proposes source cells, ERP alone computes and writes."""
import hashlib
import json
import os
import re
from contextlib import contextmanager
from threading import Thread

from coverage_check import Reread, material_rows
from mcp_client import BomClient, MODEL_TOOLS, ToolError
from wire import open_socket, post


def bound_employee(actor):
    import erp_draft
    from apps.assistant_api.models import AssistantToken

    employee = erp_draft._context(actor).employee
    secret = os.environ.get("BOM_IMPORT_MCP_TOKEN", "")
    purpose = AssistantToken.BOM_IMPORT
    if len(secret) != 64 or not secret.isascii() or not AssistantToken.objects.filter(
            employee=employee, purpose=purpose, can_act=True, revoked_at=None,
            digest=AssistantToken.hash_secret(secret, purpose)).exists():
        raise ValueError("BOM 令牌与当前企微绑定员工不符或已撤销，请由本人在 ERP 核对。")
    return employee


def publish_workbooks(employee, evidence, paths):
    from apps.boms.mcp.state import store

    sources = evidence["sources"]
    if len(sources) != len(paths):
        raise ValueError("附件数量与本次取证记录不符。")
    ids = {}
    for source, path in zip(sources, paths):
        if (source.get("scan_status") != "CLEAN" or path.name != source["name"]
                or hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]):
            raise ValueError("原件或扫描状态已变化，未提交本次资料。")
        ids[source["id"]] = store(employee, "workbook", source)
    return ids


class JobTools:
    """The model sees four tools, no token, no arbitrary upload and no write capability."""
    def __init__(self, client, workbooks):
        self.client, self.workbooks = client, workbooks
        self.tasks, self.submitted = {}, {}
        self.read = set()

    def handle(self, path, data):
        if path == "/tools":
            return self.client.model_tools
        name, args = data.get("name"), data.get("arguments")
        if path != "/call" or name not in MODEL_TOOLS or not isinstance(args, dict):
            raise ValueError("该导入步骤未开放此操作。")
        book = args.get("workbook_id")
        task = args.get("production_task_id")
        if name == "get_task_context" and book is not None and book not in self.workbooks.values():
            raise ValueError("只能核对本次企微附件。")
        if name in ("read_workbook", "submit_extraction") and (
                book not in self.workbooks.values() or "filename" in args or "content_base64" in args):
            raise ValueError("只能读取本次企微附件。")
        if name == "submit_extraction" and (book not in self.read or task not in self.tasks):
            raise ValueError("请先核对本次原表和生产任务。")
        result = self.client.call(name, args)
        if name == "read_workbook" and args.get("kind", "cells") == "cells" and result.get("items"):
            self.read.add(book)
        elif name == "get_task_context":
            self.tasks[result["production_task_id"]] = result
        elif name == "submit_extraction":
            self.submitted[result["extraction_id"]] = (book, task, result["sha256"])
        return result

    @contextmanager
    def serve(self, published):
        socket_path = published / "mcp.sock"
        with open_socket(socket_path, self.handle, expected_uid=10001) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()
                socket_path.unlink(missing_ok=True)

    def plan(self, source, extraction):
        entry = self.submitted.get(extraction)
        if not entry or self.workbooks.get(source) != entry[0]:
            raise Reread("请按本次读表、提交抽取返回的编号核对任务，不能借用其他表或历史计划。")
        offset, lines, purchases, common = 0, [], [], []
        while True:
            page = self.client.call("build_import_plan", {"extraction_id": extraction, "offset": offset, "limit": 100})
            if offset == 0:
                plan = page
            if (page["sha256"] != entry[2] or page["version"] != plan["version"]
                    or page["plan_id"] != plan["plan_id"]):
                raise Reread("翻页期间计划或附件已变化。")
            lines.extend(page["lines"]["items"])
            purchases.extend(page["purchases"]["items"])
            colors = page.get("color_plan", {})
            shared = colors.get("common_purchases", {})
            common.extend(shared.get("items", []))
            if (page["lines"]["next_offset"] is None and page["purchases"]["next_offset"] is None
                    and shared.get("next_offset") is None):
                break
            offset += 100
        if len(lines) != plan["lines"]["total"] or len(purchases) != plan["purchases"]["total"]:
            raise Reread("制造行或采购汇总未读全。")
        task = self.tasks[entry[1]]
        if len(task["products"]) > 1 or colors.get("required"):
            if (not colors.get("reply") or colors.get("next_offset") is not None
                    or len(common) != shared.get("total")):
                raise Reread("未取完分款方案和共用采购，请重新核对。")
            live = {p["id"]: (p["variant"], p["quantity"]) for p in colors["products"]}
            if live != {p["id"]: (p["variant"], p["quantity"]) for p in task["products"]}:
                raise Reread("任务款色或件数已经变化，请重新核对。")
            plan = {**plan, "color_reply": colors["reply"], "common": common}
        return plan, lines, purchases, task

    def check(self, plan):
        offset = 0
        while True:
            page = self.client.call("check_import_plan", {"plan_id": plan["plan_id"], "offset": offset, "limit": 100})
            if (type(page["exit_code"]) is not int or page["exit_code"] not in (0, 1)
                    or page["version"] != plan["version"] or not page.get("report")):
                raise ValueError("检查没有完成，本次没有保存。")
            offset = page["next_offset"]
            if offset is None:
                return page


def display_value(value):
    """单号和品名只作展示，不能冒充另一行检查结论。"""
    return " ".join(value.split()).replace("全部核对通过", "〔原文省略〕")


def make_preview(tools, evidence, result, job_id):
    targets, tickets, lines_by_product, messages = [], [], {}, []
    blocked = False
    if not 1 <= len(result["targets"]) <= 4:
        raise ValueError("每次可同时核对 1 到 4 份抽取，请按任务和附件合并款色。")
    for target in result["targets"]:
        source = target["source"]
        plan, lines, purchases, task = tools.plan(source, target["extraction_id"])
        lookup = {p["id"]: p for p in task["products"]}
        if task["task"] != plan["task"]:
            raise Reread("任务单号与本次读取结果不符。")
        messages.append(display_value(f'{task["task"]} · {source}，制造 {len(lines)} 行，采购汇总 {len(purchases)} 项'))
        for product in plan["products"]:
            pk = product["id"]
            if pk in lines_by_product:
                raise Reread("同一产品重复出现在不同抽取中，请核对用料归属。")
            item = lookup[pk]
            previous = item.get("latest_bom")
            prior = f'，已有 {previous["bom_number"]}，将另建版本' if previous else ""
            messages.append(display_value(
                f'{item["product_number"]} {item["product_name"]} {item["variant"]} × {item["quantity"]}{prior}'))
            lines_by_product[pk] = {(line["sheet"], line["source_row"]) for line in lines if line["product_id"] == pk}
            targets.append({"source": source, "product_line_id": pk})
            if "color_reply" in plan:
                for line in lines:
                    if line["product_id"] == pk:
                        messages.append(display_value(
                            f'{line["sheet"]}!{line["cell"]} {line["name"]} {line["specification"]} '
                            f'{line["supply"]} 单耗 {line["per_unit"] or "待核"} {line["unit"]} × {line["order_quantity"]} 件'))
        if "color_reply" in plan:
            for omitted in plan["color_plan"]["products"]:
                if not omitted["included"]:
                    messages.append(display_value(f'本次不建 {omitted["variant"]} × {omitted["quantity"]}'))
            messages.append("共用料整批采购，只计一次。" if plan["common"] else "本次无共用采购。")
            for row in plan["common"]:
                messages.append(display_value(f'{row["sheet"]}!{row["cell"]} {row["name"]} '
                                              f'{row["purchase_total"] or "待核"} {row["unit"]}'))
        check = tools.check(plan)
        messages.append(check["report"])
        if check["draft_blockers"]:
            blocked = True
        ticket = {"checked_id": check["checked_id"], "idempotency_key": f"wecom-{job_id}-{len(tickets)+1}"}
        if "color_reply" in plan:
            ticket["color_reply"] = plan["color_reply"]
        tickets.append(ticket)
    if blocked:
        return None, "\n".join(messages + ["请核对上述问题，尚未保存草稿。"])
    rows = material_rows(evidence, {"targets": targets, "coverage_json": result["coverage_json"]})
    for (_, pk), refs in rows.items():
        if lines_by_product[pk] != {(r["sheet"], r["row"]) for r in refs}:
            raise Reread("原表清单与逐款展开的用料行不一致，请重读原表。")
    # 只接受这个预览的本人私聊答复。新预览使用服务端签发的新编号。
    code = hashlib.sha256(json.dumps(tickets, sort_keys=True).encode()).hexdigest()[:8]
    if any("color_reply" in ticket for ticket in tickets):
        messages.append("回复下方指令将确认上述分款方案和共用采购量，并保存本次草稿。有疑问请直接说需要修改的行。")
    messages.append(f"尚未保存。核对后请回复「{job_id[:8]} 保存草稿 {code}」。")
    return {"tickets": tickets, "code": code}, "\n".join(messages)


def read_receipts(client, tickets, *, allow_missing=False):
    reports = []
    for item in tickets:
        try:
            report = client.call("readback_diff", {"idempotency_key": item["idempotency_key"]})
        except ToolError as exc:
            if allow_missing and exc.status == 404 and not reports:
                return None
            raise
        if report.get("report"):
            reports.append(report["report"])
        elif not report["readback_diff"]["matched"]:
            reports.append("已保存的 BOM 有后续变化，请到 ERP 核对原单。本次没有重复建单。")
        else:
            reports.append("缺少检查回执，结果未核实。请到 ERP 核对原单。")
        for draft in report.get("drafts", []):
            reports.append(f'{display_value(draft["bom_number"])} https://erp.cnhitree.com/boms/{draft["id"]}/edit')
    return "done", "BOM 草稿回读，请在 ERP 逐款核实。\n" + "\n".join(reports)


def run(actor, job, history, context, folder, published, paths, write_json, *, on_import_plan=None):
    employee = bound_employee(actor)
    client = BomClient(os.environ["BOM_IMPORT_MCP_URL"], os.environ["BOM_IMPORT_MCP_TOKEN"]).connect()
    preview_file = folder / "mcp-preview.json"
    latest = history[-1] if history else {}
    answer = latest.get("text", "").strip() if latest.get("source") == "本人私聊答复" else ""
    saved = json.loads(preview_file.read_text()) if preview_file.exists() else None
    if saved and saved["employee"] != str(employee.pk):
        raise ValueError("该导入预览属于原绑定员工，请本人核对。")
    if saved and saved.get("saving"):
        receipt = read_receipts(client, saved["tickets"], allow_missing=True)
        if receipt:
            return receipt
    if answer.startswith("保存草稿"):
        if not saved or answer != "保存草稿 " + saved["code"]:
            return "waiting", "保存指令与本次预览不符。请核对导入编号和最新确认码。"
        first, *others = saved["tickets"]
        bound_employee(actor)
        write_json(preview_file, {**saved, "saving": True})
        try:
            client.call("save_bom_draft", {**first, **({"additional": others} if others else {})})
        except ToolError as exc:
            if exc.status not in (404, 409):
                raise
            return "waiting", "原检查已失效或 ERP 版本有变化，未重复保存。请回复「继续导入」重新核对。"
        return read_receipts(client, saved["tickets"])
    evidence = json.loads((folder / "evidence.json").read_text())
    workbooks = publish_workbooks(employee, evidence, paths)
    tools = JobTools(client, workbooks)
    with tools.serve(published):
        for attempt in range(2):
            result = post("/run/bom-model/model.sock", "/analyze", {
                "job": job["id"], "context": context, "workbooks": workbooks,
            })
            if result["action"] == "unrelated":
                return "unrelated", ""
            preview_file.unlink(missing_ok=True)
            if on_import_plan and not attempt:
                on_import_plan()
            if result["action"] == "task":
                return None  # 已有的生产任务单录入流程会重新读取本单原件。
            if result["action"] != "bom":
                state = "waiting_file" if result["action"] == "need_file" else "waiting"
                message = result["message"].strip()
                if re.search(r"核对通过|检查通过|已保存|已确认|检查退出码", re.sub(r"\s+", "", message)):
                    message = "尚未检查或保存。请核对本次附件及生产任务单号。"
                return state, message or "请说明本次生产任务单号和需要导入的款色。"
            try:
                preview, reply = make_preview(tools, evidence, result, job["id"])
            except Reread as exc:
                if attempt:
                    raise
                context = {**context, "需重新核对的原表问题": str(exc)}
                continue
            if preview:
                write_json(preview_file, {**preview, "employee": str(employee.pk)})
            return "waiting", reply
