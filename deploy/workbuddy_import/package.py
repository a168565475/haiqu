"""生成只含 MCP 流程的 WorkBuddy 包。生产任务专用客户端由用户按需一并安装。"""
from argparse import ArgumentParser
import ast
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "accio_import"
SKILL = "haiqu-erp-import"


def task_session():
    """复用已验证的交互绑定、身份切换校验、CSRF、会话锁和图片处理。只提取所需定义。"""
    source = (SHARED / "scripts/erp.py").read_text(encoding="utf-8")
    allowed = {"ErpError", "RefusedRedirect", "state_dir", "private_state", "save", "load",
               "request", "identity", "bind", "multipart"}
    constants = {"ORIGIN", "ME", "LOGIN", "TASKS"}
    lines = source.splitlines(keepends=True)
    pieces = ['CLIENT_NAME = "WorkBuddy"\n']
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in allowed:
            allowed.remove(node.name)
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            piece = "".join(lines[first - 1:node.end_lineno])
            if node.name == "request":
                marker = "    req = Request(ORIGIN + path,"
                if piece.count(marker) != 1:
                    raise ValueError("请复核任务客户端发送入口")
                piece = piece.replace(marker, "    require_task_route(method, path)\n" + marker)
            pieces.append(piece)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "id", "") in constants:
            constants.remove(node.targets[0].id)
            pieces.append(lines[node.lineno - 1])
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            pieces.append("".join(lines[node.lineno - 1:node.end_lineno]))
    if allowed or constants:
        raise ValueError("请复核任务客户端会话依赖")
    pieces.append((HERE / "scripts/task_routes.py").read_text(encoding="utf-8"))
    text = "\n".join(pieces)
    compile(text, "task_session.py", "exec")
    return text.encode()


def build(output, *, with_tasks=False):
    files = {name: (HERE / name).read_bytes() for name in ("SKILL.md", "scripts/upload.py", "属性写法对照.md")}
    if with_tasks:
        files["scripts/erp.py"] = (HERE / "scripts/task_commands.py").read_bytes()
        files["scripts/task_session.py"] = task_session()
        for name in ("bind-mac.command", "bind-windows.cmd"):
            files[name] = (SHARED / name).read_bytes()
        task = (SHARED / "task.md").read_text(encoding="utf-8")
        fields = task.split("## 从 Excel 提取什么", 1)[1].split("## 接续已有任务与产品", 1)[0].strip()
        guide = (HERE / "task-commands.md").read_text(encoding="utf-8")
        files["task.md"] = guide.replace("{TASK_FIELDS}", fields).encode()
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
