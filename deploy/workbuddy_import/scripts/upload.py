"""只把员工指定的一份用料表传到本人的海趣 BOM 临时取证入口。"""
from argparse import ArgumentParser
import hashlib
import http.client
import json
from pathlib import Path
import re
import secrets
import sys


ENDPOINT = "/mcp/bom-import"
HOST = "erp.cnhitree.com"
LIMITS = {".xls": 25, ".xlsx": 64}


class UploadError(Exception):
    pass


def connection():
    if (Path(__file__).resolve().parents[1] / "pairing.json").exists():
        raise UploadError("本专属包请用 buddy.py upload 上传，不能借用已有连接。")
    try:
        config = json.loads((Path.home() / ".workbuddy/mcp.json").read_text(encoding="utf-8-sig"))
        server = config["mcpServers"]["haiqu-bom-import"]
        auth = server["headers"]["Authorization"]
        if server.get("disabled") or not re.fullmatch(r"Bearer [A-Za-z0-9_-]{64}", auth):
            raise ValueError
        url = server["url"]
        if url == "https://" + HOST + ENDPOINT:
            return http.client.HTTPSConnection(HOST, timeout=120), auth
        local = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})" + ENDPOINT, url)
        if local and int(local[1]) <= 65535:
            return http.client.HTTPConnection("127.0.0.1", int(local[1]), timeout=120), auth
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise UploadError("请本人核对 WorkBuddy 的海趣 BOM 配置和授权。") from exc
    raise UploadError("服务地址不在海趣 BOM 允许的范围内。")


def upload(path, *, open_connection=None):
    suffix = path.suffix.lower()
    if (suffix not in LIMITS or path.name.startswith("~$") or re.search(r'["\\\x00-\x1f]', path.name)
            or not path.is_file()):
        raise UploadError("请指定一份本机 .xls 或 .xlsx 原表。")
    size = path.stat().st_size
    if not 0 < size <= LIMITS[suffix] * 1024**2:
        raise UploadError(f"原表为空或超过 {LIMITS[suffix]} MiB。")
    boundary = secrets.token_hex(24)
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="workbook"; filename="{path.name}"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n').encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    checksum = hashlib.sha256()
    client, auth = (open_connection or connection)()
    try:
        # 直连固定入口，不接受代理、重定向、客户端自选请求头或 URL。
        with path.open("rb") as file:
            client.putrequest("POST", ENDPOINT + "/upload")
            client.putheader("Authorization", auth)
            client.putheader("Content-Type", "multipart/form-data; boundary=" + boundary)
            client.putheader("Content-Length", str(len(head) + size + len(tail)))
            client.endheaders(head)
            remaining = size
            while remaining:
                block = file.read(min(remaining, 1024**2))
                if not block:
                    raise UploadError("上传期间文件已变化，请重新上传。")
                remaining -= len(block)
                checksum.update(block)
                client.send(block)
            if file.read(1):
                raise UploadError("上传期间文件已变化，请重新上传。")
            client.send(tail)
            reply = client.getresponse()
            if reply.status in (401, 403):
                raise UploadError("请本人核对海趣 BOM 导入权限和授权。")
            if reply.status != 200:
                raise UploadError(f"未取得工作簿编号（HTTP {reply.status}），请核对原件和服务配置。")
            data = json.loads(reply.read(4096))
    finally:
        client.close()
    if (not isinstance(data, dict) or not re.fullmatch("[0-9a-f]{32}", str(data.get("workbook_id")))
            or data.get("size") != size or data.get("sha256") != checksum.hexdigest()):
        raise UploadError("工作簿回执不符，请重新核对原件。")
    receipt = {key: data[key] for key in ("workbook_id", "size", "sha256")}
    # 兼容旧版三字段回执，提示只使用固定文案，不输出服务端任意文本。
    if data.get("scan_status") in ("CLEAN", "SKIPPED"):
        receipt["scan_status"] = data["scan_status"]
        if data["scan_status"] == "SKIPPED":
            receipt["scan_message"] = "未做病毒扫描"
    return receipt


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    args = parser.parse_args()
    try:
        result = upload(args.workbook)
    except UploadError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, http.client.HTTPException):
        print("无法读取原件或取得有效回执，请核对文件、网络和海趣 BOM 配置。", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
