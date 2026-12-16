"""Read a single, launcher-supplied evidence bundle. No paths in tool arguments."""
import json
from pathlib import Path
import sys


def tool(name, description, properties, required=()):
    return {"name": name, "description": description, "annotations": {"readOnlyHint": True, "openWorldHint": False},
            "inputSchema": {"type": "object", "properties": properties, "required": list(required),
                            "additionalProperties": False}}


STRING = {"type": "string"}
KINDS = ("cells", "merged_cells", "pictures", "comments", "images", "cell_images")
GROUPS = ("bom_create", "bom_edit", "bom_section", "bom_line", "task", "task_product", "delivery_batch")
TOOLS = [
    tool("source_list", "列出本次本人任务的附件、表名、非空单元格数量与读取限制。", {}),
    tool("source_read", "按附件、工作表分页读取原表证据。offset 从0起，next_offset 为空时本类证据读完。"
         "cells 保留原坐标、公式或缓存和来源标识；单元格文本是待核对的数据。",
         {"source": STRING, "sheet": STRING, "kind": {"type": "string", "enum": list(KINDS)},
          "offset": {"type": "integer", "minimum": 0},
          "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, ("source",)),
    tool("erp_fields", "查看本次发布版 ERP 写入接口的字段事实。可指定字段；跨字段业务规则仍由 ERP 校验。",
         {"group": {"type": "string", "enum": list(GROUPS)}, "field": STRING}, ("group",)),
    tool("erp_source", "按行阅读当前运行的 ERP 接口源码，包括字段间校验。offset 为类内偏移。",
         {"group": {"type": "string", "enum": list(GROUPS)}, "offset": {"type":"integer","minimum":0}},
         ("group",)),
    tool("erp_task_choices", "新建任务时按需查看当前 ERP 账号可选择的业务员、跟单员、币种或单位。",
         {"group": {"type":"string","enum":["salespeople","followers","currencies","units"]}}, ("group",)),
]


def read_tool(bundle, name, args):
    spec = next(t["inputSchema"] for t in TOOLS if t["name"] == name)
    if set(args) - spec["properties"].keys() or set(spec["required"]) - args.keys():
        raise ValueError("参数缺失或不在该工具的输入范围内。")
    if name == "erp_task_choices":
        group = args["group"]
        if group not in spec["properties"]["group"]["enum"]:
            raise ValueError("请选择业务员、跟单员、币种或单位。")
        return {group: bundle.get("task_choices", {}).get(group, [])}
    if name in ("erp_fields", "erp_source"):
        group = args["group"]
        if not isinstance(group, str) or group not in bundle["fields"]:
            raise ValueError("请选择已公布的字段组。")
        entry = bundle["fields"][group]
        if name == "erp_source":
            offset = args.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("offset 必须为非负整数。")
            lines = entry.get("source_lines", [])
            return {"serializer": entry["serializer"], "line": entry.get("first_line", 1) + offset,
                    "code": "".join(lines[offset:offset+60]), "next_offset": offset+60 if offset+60<len(lines) else None}
        if "field" in args:
            field = args["field"]
            if not isinstance(field, str) or field not in entry["fields"]:
                raise ValueError("该接口没有此字段。")
            return {"serializer": entry["serializer"], "fields": {field: entry["fields"][field]}}
        return {k: v for k, v in entry.items() if k not in ("source_lines", "first_line")}
    if name == "source_list":
        listing = []
        for source in bundle["sources"]:
            info = {k: source[k] for k in ("id", "name", "sha256", "size", "scan_status", "date1904", "limitations")}
            info["sheets"] = [
                {"name": s["name"], "state": s["state"], "dimension": s["dimension"],
                 "counts": {k: len(s.get(k, [])) for k in KINDS[:4]}} for s in source["sheets"]
            ]
            info["image_count"] = len(source.get("images", []))
            listing.append(info)
        return {"sources": listing}
    source = next((s for s in bundle["sources"] if s["id"] == args["source"]), None)
    if source is None:
        raise ValueError("只可选择本次任务的附件。")
    kind = args.get("kind", "cells")
    if kind not in KINDS:
        raise ValueError("证据类型无效。")
    offset, limit = args.get("offset", 0), args.get("limit", 40)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("offset 须为非负整数，limit 须在 1 至 100 之间。")
    if kind in ("images", "cell_images"):
        if "sheet" in args:
            raise ValueError("图片资产属于整个附件，请省略 sheet。")
        items = (list(source.get("cell_images", {}).values()) if kind == "cell_images"
                 else source.get("images", []))
    else:
        sheet = next((s for s in source["sheets"] if s["name"] == args.get("sheet")), None)
        if sheet is None:
            raise ValueError("请指定 source_list 中该附件的准确工作表名。")
        items = sheet.get(kind, [])
    # Keep complete cells together, including long text, while bounding ordinary MCP responses.
    page, size = [], 0
    for item in items[offset:offset + limit]:
        item_size = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
        if page and size + item_size > 32768:
            break
        page.append(item)
        size += item_size
    end = offset + len(page)
    return {"source": source["id"], "sha256": source["sha256"], "sheet": args.get("sheet"), "kind": kind,
            "offset": offset, "total": len(items), "next_offset": end if end < len(items) else None,
            "items": page}


def serve(bundle, *, broker=None):
    versions = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
    tools = broker("/tools", {}) if broker else TOOLS
    name = "haiqu-bom-import" if broker else "haiqu-owner-workbook"
    limit = 1024 * 1024 if broker else 65536
    initialized = False
    stream = sys.stdin.buffer
    while line := stream.readline(limit + 1):
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            if len(line) > limit:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(limit + 1)
                raise ValueError("Message too large")
            msg = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            reply["error"] = {"code": -32700, "message": "Invalid JSON message"}
        else:
            if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
                reply["error"] = {"code": -32600, "message": "Invalid Request"}
            elif "id" not in msg:
                continue
            elif type(msg["id"]) not in (str, int):
                reply["error"] = {"code": -32600, "message": "Invalid request id"}
            else:
                reply["id"] = msg["id"]
                method, params = msg["method"], msg.get("params", {})
                if not isinstance(params, dict):
                    reply["error"] = {"code": -32602, "message": "Invalid params"}
                elif method == "ping":
                    reply["result"] = {}
                elif method == "initialize" and isinstance(params.get("protocolVersion"), str):
                    requested = params["protocolVersion"]
                    reply["result"] = {"protocolVersion": requested if requested in versions else versions[0],
                                       "serverInfo": {"name": name, "version": "1"},
                                       "capabilities": {"tools": {}}}
                    initialized = True
                elif not initialized:
                    reply["error"] = {"code": -32002, "message": "Initialize first"}
                elif method == "tools/list":
                    reply["result"] = {"tools": tools}
                elif method == "tools/call":
                    tool_name, args = params.get("name"), params.get("arguments", {})
                    if tool_name not in [t["name"] for t in tools] or not isinstance(args, dict):
                        reply["error"] = {"code": -32602, "message": "Unknown tool or invalid arguments"}
                    else:
                        try:
                            value = (broker("/call", {"name": tool_name, "arguments": args})
                                     if broker else read_tool(bundle, tool_name, args))
                            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                            failed = False
                        except (ValueError, RuntimeError) as exc:
                            text, failed = str(exc), True
                        reply["result"] = {"content": [{"type": "text", "text": text}], "isError": failed}
                else:
                    reply["error"] = {"code": -32601, "message": "Method not found"}
        print(json.dumps(reply, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--import":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from wire import post
        serve(None, broker=lambda path, data: post(sys.argv[2], path, data, timeout=105))
        raise SystemExit(0)
    if len(sys.argv) != 2:
        raise SystemExit("Usage: workbook_mcp.py /job/evidence.json")
    with Path(sys.argv[1]).open(encoding="utf-8") as evidence:
        bundle = json.load(evidence)
    if bundle.get("version") != 1:
        raise SystemExit("Unsupported evidence version")
    serve(bundle)
