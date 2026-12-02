"""Stdio MCP adapter for Haiqu's four-domain, read-only ERP service."""
import http.client
import json
import socket
import sys
from urllib.parse import urlencode
from uuid import UUID


RELATIONS = {
    "tasks": ("products", "deliveries", "boms"), "boms": ("lines",),
    "materials": ("attributes", "units"), "products": ("colors",),
    "raw-materials": (), "product-records": (),
}
PROPERTIES = {
    "resource": {"type": "string", "enum": list(RELATIONS)},
    "id": {"type": "string", "format": "uuid", "description": "详情或关联明细所需的记录 UUID。"},
    "related": {"type": "string", "enum": sorted({r for relations in RELATIONS.values() for r in relations})},
    "q": {"type": "string", "maxLength": 160, "description": "单号、编码或名称等关键词，搜索字段因资源而异。"},
    "page": {"type": "integer", "minimum": 1, "maximum": 10000},
    "page_size": {"type": "integer", "minimum": 1, "maximum": 100},
}
READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
TOOLS = [
    {"name": "erp_schema", "description": "查看 ERP 生产任务、BOM、物料及产品开放的字段和关联明细。",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}, "annotations": READ_ONLY},
    {"name": "erp_query", "description": "查询四个业务范围。tasks 是生产任务，boms 是物料清单，"
     "materials/products 是物料/产品目录，raw-materials/product-records 是物料/产品档案。"
     "按生产任务单号可用 tasks 或 boms 的 q。可从 erp_schema 查看关联明细。详情仅需 resource 和 id。",
     "inputSchema": {"type": "object", "properties": PROPERTIES, "required": ["resource"],
                     "additionalProperties": False}, "annotations": READ_ONLY},
]
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_LINE = 65536
MAX_RESPONSE = 4 * 1024 * 1024


def query_path(args):
    resource = args.get("resource")
    if set(args) - PROPERTIES.keys() or not isinstance(resource, str) or resource not in RELATIONS:
        raise ValueError("请使用 erp_query 声明的参数和资源。")
    path = "/" + resource
    if "id" in args:
        if not isinstance(args["id"], str):
            raise ValueError("id 须为记录的 UUID。")
        try:
            path += "/" + str(UUID(args["id"]))
        except ValueError as exc:
            raise ValueError("id 须为记录的 UUID。") from exc
    if "related" in args:
        if "id" not in args or args["related"] not in RELATIONS[resource]:
            raise ValueError("关联查询需要父记录 id 和对应的关联名称，可通过 erp_schema 查看。")
        path += "/" + args["related"]
    query = {k: args[k] for k in ("q", "page", "page_size") if k in args}
    if query and "id" in args and "related" not in args:
        raise ValueError("详情仅接受 resource 和 id。")
    keyword = query.get("q", "")
    if not isinstance(keyword, str) or len(keyword) > 160 or "\0" in keyword:
        raise ValueError("q 须为不含空字符且最多 160 个字符的字符串。")
    if keyword.strip() and args.get("related") == "deliveries":
        raise ValueError("交货批次只支持按页查看。")
    for key in ("page", "page_size"):
        maximum = PROPERTIES[key]["maximum"]
        if key in query and (type(query[key]) is not int or not 1 <= query[key] <= maximum):
            raise ValueError(f"{key} 须为 1 到 {maximum} 之间的整数。")
    try:
        return path + ("?" + urlencode(query) if query else "")
    except UnicodeEncodeError as exc:
        raise ValueError("q 含无效 Unicode 字符。") from exc


class ERPConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect("/run/erp-read/query.sock")


def read_erp(path):
    connection = ERPConnection("erp-reader.local", timeout=12)
    try:
        connection.request("GET", path)
        with connection.getresponse() as reply:
            if reply.status != 200:
                if reply.status == 404:
                    raise ValueError("ERP 只读服务未找到该记录或关联明细。")
                raise ValueError(f"ERP 只读服务返回 HTTP {reply.status}。")
            body = reply.read(MAX_RESPONSE + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("ERP 只读服务连接失败或超时。") from exc
    finally:
        connection.close()
    if len(body) > MAX_RESPONSE:
        raise ValueError("ERP 结果过大，请缩小每页数量或搜索范围。")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("ERP 只读服务返回的 JSON 无效。") from exc
    if not isinstance(payload, dict) or ("resources" if path == "/schema" else "data") not in payload:
        raise ValueError("ERP 只读服务返回的数据格式有误。")
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def call_tool(name, args):
    try:
        if name == "erp_schema" and args:
            raise ValueError("erp_schema 不接受参数。")
        result = read_erp("/schema" if name == "erp_schema" else query_path(args))
        return {"content": [{"type": "text", "text": result}]}
    except ValueError as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}


def error(identifier, code, message):
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


class Session:
    def __init__(self):
        self.initialized = False

    def handle(self, message):
        if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
                or not isinstance(message.get("method"), str)):
            return error(None, -32600, "Invalid Request")
        if "id" not in message:
            return None  # Notifications never trigger queries or receive responses.
        identifier = message["id"]
        if type(identifier) not in (int, str):
            return error(None, -32600, "Invalid request id")
        method = message["method"]
        params = message.get("params", {})
        if not isinstance(params, dict):
            return error(identifier, -32602, "Expected object params")
        if method == "ping":
            result = {}
        elif method == "initialize":
            version = params.get("protocolVersion")
            if not isinstance(version, str):
                return error(identifier, -32602, "Expected protocolVersion")
            result = {"protocolVersion": version if version in VERSIONS else VERSIONS[0],
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "haiqu-erp-read", "version": "1.0"}}
            self.initialized = True
        elif not self.initialized:
            return error(identifier, -32002, "Initialize the MCP session first")
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            if name not in ("erp_query", "erp_schema") or not isinstance(args, dict):
                return error(identifier, -32602, "Unknown tool or invalid arguments object")
            result = call_tool(name, args)
        else:
            return error(identifier, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": identifier, "result": result}


def serve():
    session = Session()
    stdin = sys.stdin.buffer
    while line := stdin.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = stdin.readline(MAX_LINE + 1)
            reply = error(None, -32600, "Message too large")
        else:
            try:
                message = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                reply = error(None, -32700, "Parse error")
            else:
                reply = session.handle(message)
        if reply is not None:
            print(json.dumps(reply, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    serve()
