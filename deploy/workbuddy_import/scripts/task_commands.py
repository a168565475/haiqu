"""随可选的生产任务工具打包，只接受命名操作。会话和附件处理取自现行绑定客户端。"""
import argparse
from datetime import date
from uuid import UUID

from task_session import (
    ErpError, HTTPCookieProcessor, RefusedRedirect, HTTPException, URLError, CookieJar, Path, ME, TASKS,
    bind, build_opener, identity, json, load, multipart, private_state, request, save, sys, urlencode,
)


def task_operation(args):
    if args.command in ("find-task", "find-product"):
        root = TASKS if args.command == "find-task" else "/api/v1/products/"
        return "GET", root + "?" + urlencode({"q": args.text, "page": args.page}), None, None
    if args.command in ("task", "product"):
        root = TASKS if args.command == "task" else "/api/v1/product-catalog/"
        return "GET", f"{root}{UUID(args.id)}/", None, None
    if args.command == "task-options":
        return "GET", TASKS + "options/?scope=full", None, None
    if args.command == "reserve-number":
        body = {"order_date": date.fromisoformat(args.order_date).isoformat()}
        return "POST", TASKS + "reserve-contract-number/", json.dumps(body).encode(), "application/json"
    if args.command != "task-draft":
        raise ErpError("请选择生产任务操作。")
    data = sys.stdin.buffer.read() if args.json_file == "-" else Path(args.json_file).read_bytes()
    payload = json.loads(data.decode("utf-8-sig"))
    if not isinstance(payload, dict) or set(payload) & {
        "intent", "status", "bom_sync_mode", "bom_sync_token", "production_task_product_update", "sections",
    }:
        raise ErpError("只能提交新生产任务草稿的字段。")
    if args.image:
        content, mime = multipart({"payload": json.dumps(payload, ensure_ascii=False)},
                                  [(key, Path(filename)) for key, filename in args.image])
        return "POST", TASKS, content, mime
    return "POST", TASKS, json.dumps(payload).encode(), "application/json"


def run(args):
    op = None if args.command in ("bind", "whoami") else task_operation(args)
    jar = CookieJar()
    opener = build_opener(RefusedRedirect(), HTTPCookieProcessor(jar))
    with private_state() as state:
        if args.command == "bind":
            return bind(opener, jar, args, state)
        expected = load(state, jar)
        me = request(opener, jar, "GET", ME)
        user = identity(me, expected)
        if op is None:
            return {"status": 200, "data": user}
        version = (me.get("account_switch") or {}).get("identity_version")
        result = request(opener, jar, *op, version=version)
        save(state, user, jar)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="海趣生产任务单")
    sub = parser.add_subparsers(dest="command", required=True)
    auth = sub.add_parser("bind")
    auth.add_argument("--username")
    auth.set_defaults(password_stdin=False)
    sub.add_parser("whoami")
    sub.add_parser("task-options")
    for name in ("task", "product"):
        sub.add_parser(name).add_argument("id")
    for name in ("find-task", "find-product"):
        query = sub.add_parser(name)
        query.add_argument("text")
        query.add_argument("--page", type=int, default=1)
    sub.add_parser("reserve-number").add_argument("order_date")
    draft = sub.add_parser("task-draft")
    draft.add_argument("--json-file", required=True)
    draft.add_argument("--image", nargs=2, action="append", metavar=("FIELD", "FILE"))
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except ErpError as exc:
        result = {"status": exc.status, "error": str(exc)}
    except (URLError, HTTPException, OSError, EOFError, ValueError, KeyError, TypeError):
        result = {"status": 0, "error": "资料或回执不完整，请先按完整任务单号查回。"}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if "error" not in result and 200 <= result.get("status", 0) < 300 else 1


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
