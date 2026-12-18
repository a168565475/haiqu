"""生成只含 MCP 流程的 WorkBuddy 包。生产任务专用客户端由用户按需一并安装。"""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
SKILL = "haiqu-erp-import"
PILOT = "hitree-bom-pilot"


def build(output, *, with_tasks=False):
    files = {name: (HERE / name).read_bytes() for name in ("SKILL.md", "scripts/upload.py", "属性写法对照.md")}
    if with_tasks:
        files["scripts/erp.py"] = (HERE / "scripts/task_commands.py").read_bytes()
        files["scripts/task_session.py"] = (HERE / "scripts/task_routes.py").read_bytes()
        files["task.md"] = (HERE / "task-commands.md").read_bytes()
        for name in ("bind-mac.command", "bind-windows.cmd"):
            files[name] = (HERE / name).read_bytes()
    _write_skill(output, SKILL, files)


def _write_skill(output, root, files):
    with ZipFile(output, "w") as package:
        for name, data in files.items():
            info = ZipInfo(f"{root}/{name}")
            info.create_system = 3
            mode = {"bind-mac.command": 0o100755, "pairing.json": 0o100600}.get(name, 0o100644)
            info.external_attr = mode << 16
            package.writestr(info, data, compress_type=ZIP_DEFLATED)


def _pilot_guide():
    # 复用同一份核单、选档和保存规则，只替换手动连接入口，在首单明确跳过建档。
    source = (HERE / "SKILL.md").read_text(encoding="utf-8")
    _, start, rest = source.partition("上传或读表成功且")
    body = start + rest
    if not start or any(body.count(key) != 1 for key in ("scripts/upload.py", "确认没有相近品名后", "对新写法，")):
        raise ValueError("通用导入指引已变化，请先核对专用包说明。")
    body = body.replace("scripts/upload.py", "scripts/buddy.py upload")
    body = body.replace("对新写法，", "首单遇到新写法留待核。仅在首单复核后的新单中，对新写法，")
    body = body.replace("确认没有相近品名后", "**首单跳过本段。** 后续获准建档且确认没有相近品名后")
    return ((HERE / "FIRST_USE.md").read_text(encoding="utf-8").rstrip() + "\n\n" + body).encode("utf-8")


def build_paired(output, *, invitation=None):
    """生成单技能包。邀请只能由受控签发流程传入，省略时只用于本机检查包结构。"""
    if invitation is not None and (
        not isinstance(invitation, str) or not re.fullmatch(r"[A-Za-z0-9_-]{64}", invitation)
    ):
        raise ValueError("首次配对邀请格式无效。")
    files = {"SKILL.md": _pilot_guide()}
    for name in ("属性写法对照.md", "scripts/buddy.py", "scripts/upload.py"):
        files[name] = (HERE / name).read_bytes()
    if invitation is not None:
        files["pairing.json"] = json.dumps({"version": 1, "invitation": invitation}).encode("ascii")

    archive = BytesIO()
    _write_skill(archive, PILOT, files)
    if isinstance(output, BytesIO):
        if output.getvalue():
            raise FileExistsError("请使用空缓冲区。")
        output.write(archive.getvalue())
        return

    # 同目录内原子发布，只创建新文件。输出名已占用时不能覆盖之前签发的包。
    path = Path(output)
    with NamedTemporaryFile(dir=path.parent, prefix=".hitree-bom-") as staging:
        staging.write(archive.getvalue())
        staging.flush()
        os.fsync(staging.fileno())
        os.link(staging.name, path)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--with-tasks", action="store_true", help="另附生产任务专用客户端")
    mode.add_argument("--paired-stdin", action="store_true", help="仅从私密管道接收首次配对邀请")
    args = parser.parse_args()
    if args.paired_stdin:
        if sys.stdin.isatty():
            parser.error("请让签发命令直接通过管道提供邀请。")
        raw = sys.stdin.buffer.read(67)
        if not re.fullmatch(rb"[A-Za-z0-9_-]{64}\r?\n?", raw):
            parser.error("未收到有效的专属邀请，没有生成安装包。")
        build_paired(args.output, invitation=raw.strip().decode("ascii"))
    else:
        build(args.output, with_tasks=args.with_tasks)
