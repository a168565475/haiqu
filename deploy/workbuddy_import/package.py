"""生成只含 MCP 流程的 WorkBuddy 包。生产任务专用客户端由用户按需一并安装。"""
from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
SKILL = "haiqu-erp-import"


def build(output, *, with_tasks=False):
    files = {name: (HERE / name).read_bytes() for name in ("SKILL.md", "scripts/upload.py", "属性写法对照.md")}
    if with_tasks:
        files["scripts/erp.py"] = (HERE / "scripts/task_commands.py").read_bytes()
        files["scripts/task_session.py"] = (HERE / "scripts/task_routes.py").read_bytes()
        files["task.md"] = (HERE / "task-commands.md").read_bytes()
        for name in ("bind-mac.command", "bind-windows.cmd"):
            files[name] = (HERE / name).read_bytes()
    with ZipFile(output, "w") as package:
        for name, data in files.items():
            info = ZipInfo(f"{SKILL}/{name}")
            info.create_system = 3
            info.external_attr = (0o100755 if name == "bind-mac.command" else 0o100644) << 16
            package.writestr(info, data, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--with-tasks", action="store_true", help="另附生产任务专用客户端")
    args = parser.parse_args()
    build(args.output, with_tasks=args.with_tasks)
