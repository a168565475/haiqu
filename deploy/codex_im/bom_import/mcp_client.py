"""Trusted WeCom worker only. Connect to the ERP BOM endpoint, never a model-selected URL."""
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import re
from uuid import uuid4

SERVER = "haiqu-bom-import"
PATH = "/mcp/bom-import"
VERSION = "2025-11-25"
MODEL_TOOLS = ("read_workbook", "get_task_context", "search_catalog", "submit_extraction")
ALL_TOOLS = (*MODEL_TOOLS, "list_catalog_batch", "apply_catalog_batch",
             "create_material_entry", "propose_attribute_alias", "confirm_attribute_alias",
             "build_import_plan", "check_import_plan", "save_bom_draft", "readback_diff")


class ToolError(ValueError):
    def __init__(self, payload):
        self.status = payload["status"]
        message = json.dumps(payload["error"], ensure_ascii=False)[:550]
        if payload.get("report"):
            message = payload["report"] + "\n" + message
        super().__init__(f"ERP 导入工具返回 {self.status}，{message}")


class BomClient:
    def __init__(self, url, token):
        if url == "https://erp.cnhitree.com" + PATH:
            self.address = (HTTPSConnection, "erp.cnhitree.com")
        elif re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}" + PATH, url):
            self.address = (HTTPConnection, url.split("/")[2])
        else:
            raise ValueError("请核对 ERP 的 BOM 导入服务地址。")
        if not re.fullmatch(r"[0-9a-zA-Z_-]{64}", token):
            raise ValueError("请由机器人绑定员工本人在 ERP 领取 BOM 专用令牌并在私有配置中设置。")
        self._token = token

    def rpc(self, method, params, *, notify=False):
        cls, host = self.address
        connection = cls(host, timeout=90)
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            msg["id"] = uuid4().hex
        headers = {"Authorization": "Bearer " + self._token, "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": VERSION}
        try:
            connection.request("POST", PATH, json.dumps(msg, ensure_ascii=False, allow_nan=False).encode(), headers)
            response = connection.getresponse()
            if notify and response.status == 202:
                return
            if response.status in (401, 403):
                raise RuntimeError("请在 ERP 核对本人令牌、当前任职和 BOM 导入权限。")
            if response.status != 200 or notify:
                raise RuntimeError(f"ERP 导入服务返回 HTTP {response.status}。请核对当前导入结果。")
            raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("ERP 返回资料过多，请缩小检索范围。")
            obj = json.loads(raw)
        except (OSError, HTTPException, json.JSONDecodeError) as exc:
            raise RuntimeError("未收到完整的 ERP 导入回执，请回复「重试导入」核对原单。") from exc
        finally:
            connection.close()
        if (obj.get("jsonrpc") != "2.0" or obj.get("id") != msg["id"]
                or "error" in obj or not isinstance(obj.get("result"), dict)):
            raise RuntimeError("ERP 导入服务回复异常，请核对部署版本。")
        return obj["result"]

    def connect(self):
        meta = self.rpc("initialize", {"protocolVersion": VERSION, "capabilities": {},
                        "clientInfo": {"name": "haiqu-wecom-import", "version": "1.0"}})
        if meta["serverInfo"]["name"] != SERVER or meta["protocolVersion"] != VERSION:
            raise RuntimeError("ERP 导入服务名称或版本与配置不符。")
        self.rpc("notifications/initialized", {}, notify=True)
        tools = self.rpc("tools/list", {})["tools"]
        if sorted(t["name"] for t in tools) != sorted(ALL_TOOLS):
            raise RuntimeError("导入服务的工具清单有变化，已停止本次导入。")
        self.model_tools = [t for t in tools if t["name"] in MODEL_TOOLS]
        return self

    def call(self, name, args):
        if name not in ALL_TOOLS:
            raise ValueError("未开放此操作。")
        result = self.rpc("tools/call", {"name": name, "arguments": args})
        if result["isError"]:
            raise ToolError(result["structuredContent"])
        return result["structuredContent"]
