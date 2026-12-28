"""对话里的文件：收上传、变成文字、按行读、生成下载。

存盘用自己的编号，不用原文件名。解析在单独的进程里做（见 ``extract.py``），网页服务只存盘，不解析。
"""
import hashlib
import itertools
import json
import logging
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterable
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.ai_gateway.models import LLMProvider
from apps.imports.security import scan_upload

from .models import AssistantFile, AssistantSettings, FileKind, FileState
from .prompts import as_material

logger = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024
MAX_PER_QUESTION = 5
MAX_KEPT = 100  # 每人还没过期的上传
KEEP = timedelta(days=30)
UNSENT = timedelta(days=1)
READ_CHARS = 16_000  # 一次给模型最多这么多字
READ_ROWS = 300
EXTRACT_SECONDS = 90

_ZIP, _OLE = b"PK\x03\x04", b"\xd0\xcf\x11\xe0"
TEXT_TYPES = {".xlsx": _ZIP, ".xlsm": _ZIP, ".docx": _ZIP, ".xls": _OLE, ".csv": b"", ".txt": b""}
RAW_TYPES = {".pdf": ("application/pdf", b"%PDF"), ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
             ".jpg": ("image/jpeg", b"\xff\xd8\xff"), ".jpeg": ("image/jpeg", b"\xff\xd8\xff")}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_one_at_a_time = threading.Lock()  # 解析最占内存，同时只做一个


def root() -> Path:
    return Path(settings.MEDIA_ROOT) / "assistant_files"


def folder(file: AssistantFile) -> Path:
    return root() / str(UUID(str(file.pk)))


def source(file: AssistantFile) -> Path:
    return folder(file) / f"source{file.suffix}"


# ── 收上传 ──


def reads_originals(config: AssistantSettings) -> bool:
    """PDF 和图片能不能原样发给模型：管理员开了，而且现在用的这一家接了（DeepSeek 还没有接）。"""
    return config.raw_files_enabled and config.provider == LLMProvider.OPENAI


def _check_type(suffix: str, consent: bool) -> None:
    if suffix in TEXT_TYPES:
        return
    if suffix not in RAW_TYPES:
        raise ValidationError("只能传 Excel、CSV、Word（docx）和文本文件。")
    if not reads_originals(AssistantSettings.load()):
        raise ValidationError("PDF 和图片还没有开放。请改传 Excel、Word 或文本文件。")
    if not consent:
        raise ValidationError("PDF 和图片会原样发给模型公司，请先勾选同意再上传。")


def _check_content(path: Path, suffix: str) -> None:
    with path.open("rb") as stream:
        head = stream.read(16)
    if suffix in RAW_TYPES:
        if not head.startswith(RAW_TYPES[suffix][1]):
            raise ValidationError("文件内容和后缀不一致，请重新另存再上传。")
    elif TEXT_TYPES[suffix] and not head.startswith(TEXT_TYPES[suffix]):
        if head.startswith(_OLE):
            raise ValidationError("文件有密码，或者是旧格式改了后缀。请去掉密码，用 Excel 或 Word 另存为 xlsx、docx。")
        raise ValidationError("文件内容和后缀不一致。有些系统导出的 xls 其实是网页，请用 Excel 打开后另存为 xlsx 再上传。")
    elif not TEXT_TYPES[suffix] and b"\0" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValidationError("这不是文本文件。")


def save_upload(uploaded, *, employee, tester=None, consent: bool = False) -> AssistantFile:
    name = " ".join(Path(uploaded.name or "文件").name.split())[-200:]
    suffix = Path(name).suffix.lower()
    _check_type(suffix, consent)
    if not 0 < uploaded.size <= MAX_BYTES:
        raise ValidationError(f"文件不能是空的，也不能超过 {MAX_BYTES // 1024 // 1024} MB。")
    if AssistantFile.objects.filter(employee=employee, kind=FileKind.UPLOAD, expires_at__gt=timezone.now()).count() >= MAX_KEPT:
        raise ValidationError(f"已经存了 {MAX_KEPT} 个文件，请先到“我的智能体”里删掉一些。")
    file = AssistantFile(id=uuid4(), employee=employee, tested_by=tester, kind=FileKind.UPLOAD, name=name, suffix=suffix,
                         send_original=suffix in RAW_TYPES, expires_at=timezone.now() + KEEP)
    folder(file).mkdir(parents=True)
    try:
        digest = hashlib.sha256()
        with source(file).open("wb") as target:
            for chunk in uploaded.chunks():
                file.size_bytes += len(chunk)
                if file.size_bytes > MAX_BYTES:
                    raise ValidationError(f"文件不能超过 {MAX_BYTES // 1024 // 1024} MB。")
                digest.update(chunk)
                target.write(chunk)
        _check_content(source(file), suffix)
        file.scan_status, _ = scan_upload(source(file))
        file.content_hash = digest.hexdigest()
        file.state = FileState.READY if file.send_original else FileState.NEW
        file.save(force_insert=True)
    except BaseException:
        shutil.rmtree(folder(file), ignore_errors=True)
        raise
    return file


# ── 变成文字、按行读 ──


def prepare(file: AssistantFile) -> AssistantFile:
    """第一次读的时候才解析，结果存盘；读不了的原因也记下来，不会反复试。"""
    if file.state != FileState.NEW:
        return file
    with _one_at_a_time:
        file.refresh_from_db()
        if file.state != FileState.NEW:
            return file
        try:
            done = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("extract.py")), str(source(file)), str(folder(file))],
                                  capture_output=True, timeout=EXTRACT_SECONDS, check=False)
            outline = json.loads(done.stdout) if done.returncode == 0 else {"error": "", "detail": f"exit {done.returncode}"}
        except (subprocess.TimeoutExpired, ValueError) as exc:
            outline = {"error": "", "detail": type(exc).__name__}
    if "sheets" in outline:
        file.state, file.outline = FileState.READY, outline
    else:
        logger.warning("assistant file unreadable file=%s detail=%s", file.pk, outline.get("detail", ""))
        file.state, file.error = FileState.FAILED, outline["error"] or "文件内容太多或太复杂，读不了。请只留要问的那张表再上传。"
    file.save(update_fields=["state", "outline", "error", "updated_at"])
    return file


def _column(letters: str) -> int:
    index = 0
    for letter in letters.upper():
        index = index * 26 + ord(letter) - 64
    return index - 1


def _letters(count: int) -> str:
    def one(index):
        return ("" if index < 26 else chr(64 + index // 26)) + chr(65 + index % 26)
    return " | ".join(one(index) for index in range(min(count, 100)))


def _amount(text: str) -> Decimal | None:
    text = re.sub(r"[,，\s]", "", text)
    return Decimal(text) if re.fullmatch(r"-?\d+(?:\.\d+)?", text) else None


def _line(number: int, cells: list[str]) -> str:
    return f"{number} | " + " | ".join(cells)


def read_rows(file: AssistantFile, *, sheet: int | None = None, from_row: int = 1, find: str = "", total: str = "") -> dict:
    """读一张表的一段。行号照 Excel 的；给 ``find`` 只留同时含这些词的行；``total`` 是要合计的列。"""
    from .tool_queries import _has_words, _words

    sheets = file.outline["sheets"]
    if sheet is None:
        index = next((i for i, item in enumerate(sheets) if item["rows"] and not item.get("hidden")), 0)
    elif 1 <= sheet <= len(sheets):
        index = sheet - 1
    else:
        raise ValidationError(f"只有 {len(sheets)} 张表。")
    words, lines, used, matched, more = _words(find), [], 0, 0, None
    first, added, counted, skipped = "", Decimal(0), 0, 0
    with (folder(file) / f"{index}.jsonl").open(encoding="utf-8") as rows:
        for number, *cells in map(json.loads, rows):
            first = first or _line(number, cells)
            if number < from_row or (words and not _has_words(words, *cells)):
                continue
            matched += 1
            if total:
                position = _column(total)
                value = _amount(cells[position]) if position < len(cells) else None
                if value is not None:
                    added, counted = added + value, counted + 1
                elif position < len(cells) and cells[position]:
                    skipped += 1
            text = _line(number, cells)
            if more is None and lines and (used + len(text) > READ_CHARS or len(lines) >= READ_ROWS):
                more = number
            if more is None:
                lines.append(text[:READ_CHARS])
                used += len(text) + 1
            elif not total and not words:
                break  # 只是往下读，不用把剩下的都看完
    info = sheets[index]
    result = {
        "file": file.number, "sheet": index + 1, "sheet_rows": info["rows"], "columns": _letters(info["columns"]),
        "content": as_material("\n".join(lines)) if lines else None, "shown_rows": len(lines), "next_row": more,
        "matched_rows": matched if words else None, "first_row": as_material(first) if lines and first != lines[0] else None,
    }
    if total:
        result["sum"] = {"column": total.upper(), "total": added, "rows_added": counted, "rows_not_a_number": skipped}
    if len(sheets) > 1:
        result["sheets"] = [{"sheet": n, "name": as_material(item["name"][:60]), "rows": item["rows"], "hidden": item.get("hidden")}
                            for n, item in enumerate(sheets, 1)]
    if info.get("cut"):
        result["cut"] = "这张表太长，只读了前面的部分，合计和查找也只算这部分。"
    return result


# ── 给模型看的附件说明 ──

MARK = "\n\n[附件]\n"  # 和问题分开：判断“是不是他说的话”时要去掉这一段


def attachment_note(files: Iterable[AssistantFile], *, now: bool) -> str:
    lines = []
    for file in files:
        how = "用 read_file 读" if not file.send_original else "原件附在后面" if now else "原件当时看过，没有保留；要再看请他重新上传"
        lines.append(f"附件 {file.number}：{as_material(file.name)}（{how}）")
    return MARK + "\n".join(lines) if lines else ""


# ── 导出 ──


def save_export(name: str, write, *, actor) -> AssistantFile:
    """``write(path)`` 负责写文件。"""
    file = AssistantFile(id=uuid4(), employee=actor.employee, tested_by_id=actor.tester_id, conversation_id=actor.conversation_id,
                         turn_id=actor.turn_id, kind=FileKind.EXPORT, name=name, suffix=".xlsx", state=FileState.READY,
                         expires_at=timezone.now() + KEEP)
    folder(file).mkdir(parents=True)
    try:
        write(source(file))
        file.size_bytes = source(file).stat().st_size
        file.save(force_insert=True)
    except BaseException:
        shutil.rmtree(folder(file), ignore_errors=True)
        raise
    return file


# ── 清理 ──


def remove(rows) -> None:
    """删记录，事务提交后删磁盘上的。"""
    folders = [folder(file) for file in rows]
    AssistantFile.objects.filter(pk__in=[file.pk for file in rows]).delete()
    transaction.on_commit(lambda: [shutil.rmtree(path, ignore_errors=True) for path in folders])


def clean_up(now=None) -> None:
    """到期的、传了一天还没发出去的删掉；磁盘上没有记录对应的（删对话时没删成、上传到一半断掉）放一天后也删。"""
    now = now or timezone.now()
    remove(list(AssistantFile.objects.filter(Q(expires_at__lt=now) | Q(kind=FileKind.UPLOAD, turn=None, created_at__lt=now - UNSENT))[:1000]))
    if not root().is_dir():
        return
    for path in itertools.islice(root().iterdir(), 5000):
        try:
            key = UUID(path.name)
        except ValueError:
            continue
        if path.stat().st_mtime < time.time() - 86400 and not AssistantFile.objects.filter(pk=key).exists():
            shutil.rmtree(path, ignore_errors=True)
