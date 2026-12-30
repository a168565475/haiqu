"""审批单的附件：打印时才向企业微信取，取过的加密存在磁盘上，不再重取。

照片、截图缩到够打印的大小再存；PDF 原样存；其他格式打不了，只记名字。
"""
import json
import os
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.views.decorators.debug import sensitive_variables
from PIL import Image, ImageOps

from .client import WeComError
from .credentials import CredentialError, decrypt_secret_bytes, encrypt_secret_bytes

LONG_SIDE = 1600
PICTURE, PDF, OTHER, MISSING = "picture", "pdf", "other", "missing"


def stored_path(corp_id, media_id):
    key = sha256(f"{corp_id}:{media_id}".encode()).hexdigest()
    return Path(settings.MEDIA_ROOT) / "wecom_approvals" / key[:2] / key


@sensitive_variables()
def prepared(name, content):
    """返回（种类，要存的内容）。"""
    if content.startswith(b"%PDF"):
        return PDF, content
    try:
        with Image.open(BytesIO(content)) as image:
            image.draft("RGB", (LONG_SIDE, LONG_SIDE))
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA")
            image.thumbnail((LONG_SIDE, LONG_SIDE))  # 先缩小，后面几步才不占内存
            image = ImageOps.exif_transpose(image)  # 手机照片的方向写在照片信息里
            if image.mode == "RGBA":
                flat = Image.new("RGB", image.size, "white")
                flat.paste(image, mask=image.getchannel("A"))
                image = flat
            buffer = BytesIO()
            image.save(buffer, "JPEG", quality=82)
            return PICTURE, buffer.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return OTHER, b""


@sensitive_variables()
def saved(path):
    try:
        head, content = decrypt_secret_bytes(path.read_bytes()).split(b"\n", 1)
        return {**json.loads(head), "content": content}
    except (OSError, ValueError, CredentialError):
        return None


@sensitive_variables()
def fetch(client, media_id):
    """一个附件：{name, kind, content}。企业微信说已经没有了的，kind 是 missing，不存，下次再试。"""
    path = stored_path(client.corp_id, media_id)
    found = saved(path)
    if found:
        return found
    try:
        name, content = client.media(media_id)
    except WeComError as error:
        if error.code != "APPROVAL_FILE_GONE":
            raise
        return {"name": "", "kind": MISSING, "content": b""}
    kind, content = prepared(name, content)
    head = json.dumps({"name": name, "kind": kind}, ensure_ascii=False).encode()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    draft = path.with_name(f"{path.name}.{uuid4().hex}")
    with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output:
        output.write(encrypt_secret_bytes(head + b"\n" + content))
    os.replace(draft, path)
    return {"name": name, "kind": kind, "content": content}
