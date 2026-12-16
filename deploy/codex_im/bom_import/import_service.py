"""Owner-private WeCom import conversation and durable ERP draft receipts."""
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import uuid
from contextlib import ExitStack, closing, contextmanager
from email import policy
from email.parser import BytesParser
from pathlib import Path

from wire import listen, post
from coverage_check import Reread, material_rows


JOBS = Path(os.environ.get("BOM_JOBS", "/jobs"))
STATE = Path(os.environ.get("BOM_STATE", "/state"))
BACKEND = Path(os.environ.get("BOM_BACKEND", "/app"))
OWNER = "MigrAtioNtestidentity8f2194d1"
LOCK = threading.Lock()
STATUS_WORDS = {"查看导入结果", "导入结果", "导入进度"}
RETRY_WORDS = {"重试导入", "继续导入"}


def decode(path, headers, raw):
    if path == "/clarify":
        return json.loads(raw)
    if path != "/submit" or not headers.get("Content-Type", "").startswith("multipart/form-data;"):
        raise ValueError("仅接收企微导入附件。")
    envelope = ("Content-Type: " + headers["Content-Type"] + "\r\nMIME-Version: 1.0\r\n\r\n").encode()
    message = BytesParser(policy=policy.default).parsebytes(envelope + raw)
    result = {"files": [], "caption": ""}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        value = part.get_payload(decode=True)
        if name == "files":
            if not value or len(value) > 20 * 1024 * 1024 or len(result["files"]) >= 4:
                raise ValueError("每次最多接收四张表，每张不能超过 20 MiB。")
            filename = (part.get_filename() or "").replace("\\", "/").rsplit("/", 1)[-1]
            if not filename or filename in (".", "..") or any(ord(c) < 32 for c in filename):
                raise ValueError("附件名称无效。")
            if Path(filename).suffix.lower() not in (".xls", ".xlsx"):
                suffix = ".xlsx" if value.startswith(b"PK\x03\x04") else ".xls" if value.startswith(bytes.fromhex("D0CF11E0A1B11AE1")) else ""
                if not suffix:
                    raise ValueError("这个附件无法识别为 Excel 工作簿。")
                filename += suffix
            if len(filename.encode("utf-8")) > 255:
                raise ValueError("附件名称超过 255 字节，请缩短文件名。")
            result["files"].append((filename, value))
        elif name in ("message_id", "caption"):
            result[name] = value.decode("utf-8")
    if not result["files"]:
        raise ValueError("未收到可读取的 Excel 附件。")
    return result


@contextmanager
def database():
    with closing(sqlite3.connect(STATE / "imports.sqlite3", timeout=15)) as conn, conn:
        conn.row_factory = sqlite3.Row
        yield conn


def initialize():
    JOBS.mkdir(exist_ok=True)
    STATE.mkdir(exist_ok=True)
    with database() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, files TEXT NOT NULL, history TEXT NOT NULL, state TEXT NOT NULL, reply TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY, job TEXT NOT NULL, response TEXT
            );
            CREATE TABLE IF NOT EXISTS upload_intents (
                job TEXT NOT NULL, signature TEXT NOT NULL, PRIMARY KEY(job, signature)
            );
            CREATE INDEX IF NOT EXISTS matching_upload ON upload_intents(signature);
        """)


def write_json(path, value):
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    temp.replace(path)


def file_paths(job):
    return [JOBS / job["id"] / item for item in json.loads(job["files"])]


def decisions(folder, text):
    confirmed = folder / "confirmed.json"
    answers = json.loads(confirmed.read_text()) if confirmed.exists() else {}
    questions = folder / "choices.json"
    if not questions.is_file() or not text:
        return answers, False
    options = json.loads(questions.read_text())
    key = text.strip()
    for option in options:
        if key == option["label"] or (option["kind"] == "quantity" and key.startswith(option["label"] + " ")):
            if option["kind"] == "quantity":
                reason = key[len(option["label"]):].strip()
                if not reason:
                    continue
                answers.setdefault(option["target"], {})["quantity_difference_reason"] = reason
            elif option["kind"] == "product":
                answers.setdefault(option["target"], {}).update(product_line_id=option["id"], product_line_confirmed=True)
            elif option["kind"] == "revision":
                answers.setdefault(option["target"], {})["revision_of"] = option["id"]
            write_json(confirmed, answers)
            return answers, True
    return answers, False


def validate_plan(actor, result, job, history, answers):
    import erp_draft
    from task_draft import store_task

    action = result["action"]
    if action == "unrelated":
        return "unrelated", ""
    if action == "need_file":
        return "waiting_file", result["message"] + "\n请把这次需要补充的表发到本私聊。"
    if action == "clarify":
        return "waiting", result["message"] or "请告诉我表格对应的生产任务单号。"
    if action == "task":
        state, reply = store_task(actor, json.loads(result["task_json"]), {**dict(job), "history": json.dumps(history)})
        if state == "done" and result.get("has_bom"):
            return "waiting", reply + "\n用料原表已保留。任务通过 PMC 确认后，回复「继续导入」即可接着处理 BOM。"
        return state, reply
    if action != "bom" or not result.get("targets"):
        raise ValueError("Codex 没有给出可核对的任务产品和用料。")
    if "BOM_IMPORT_MCP_URL" in os.environ:
        raise ValueError("BOM 需通过员工专用 MCP 重新看表和检查。请核对员工令牌后重试。")
    paths = file_paths(job)
    coverage = material_rows(json.loads((JOBS / job["id"] / "evidence.json").read_text()), result)
    plans, issues, choices = [], [], []
    verified_text = [e["text"] for e in history if e["source"] == "本人私聊答复"]
    products = set()
    for target in result["targets"]:
        match = re.fullmatch(r"file_([1-9]\d*)", target["source"])
        if not match or int(match[1]) > len(paths):
            raise ValueError("识别结果没有对应到实际附件。")
        path = paths[int(match[1]) - 1]
        target_key = target["source"] + "/" + target["task_number"] + "/" + target["product_line_id"]
        selected = answers.get(target_key, {})
        product_id = selected.get("product_line_id", target["product_line_id"])
        if product_id in products:
            raise ValueError("同一产品出现多份用料数据，请说明要合并还是选用其中一份。")
        products.add(product_id)
        entry = dict(task_number=target["task_number"], product_line_id=product_id,
                     filename=path.name, content=path.read_bytes(), sections=json.loads(target["sections_json"]),
                     product_evidence=json.loads(target["product_evidence_json"]), trusted_answers=verified_text,
                     expected_source_rows=coverage[target["source"], target["product_line_id"]])
        entry.update({k:v for k,v in selected.items() if k != "product_line_id"})
        preview = erp_draft.prepare(actor, **entry)
        if not preview["ready"]:
            for issue in preview["issues"]:
                location = f"{issue.get('sheet') or ''} {issue.get('row') or ''}".strip()
                if issue["code"] in ("mapping_required", "invalid_mapping", "missing_source_row", "unexpected_source_row"):
                    raise Reread(f"{location} {issue['message']}")
                issues.append(f"{location} {issue['message']}".strip())
                if issue["code"] in ("product_ambiguous", "product_evidence"):
                    for candidate in erp_draft.lookup(actor, task_number=target["task_number"])["products"]:
                        label = "选 " + str(len(choices) + 1)
                        choices.append(dict(kind="product", label=label, target=target_key, id=candidate["id"]))
                        issues.append(f"回复「{label}」：{candidate['product_name']} {candidate['color']}，{candidate['quantity']} 件")
                elif issue["code"] == "quantity_conflict":
                    label = "数量说明" + str(len(choices) + 1)
                    choices.append(dict(kind="quantity", label=label, target=target_key))
                    issues.append(f"请回复「{label} 具体原因」，ERP 将保留你的原话。")
                elif issue.get("existing_bom_id"):
                    label = "另建版本 " + str(len(choices) + 1)
                    choices.append(dict(kind="revision", label=label, target=target_key, id=str(issue["existing_bom_id"])))
                    issues.append(f"如需新建草稿版本，回复「{label}」。")
        else:
            plans.append({**entry, "preview_digest": preview["preview_digest"]})
    write_json(JOBS / job["id"] / "choices.json", choices)
    if issues:
        return "waiting", "\n".join(dict.fromkeys(issues))
    receipts = erp_draft.commit_many(actor, plans=plans)
    if isinstance(receipts, dict):
        receipts = receipts.get("results", [receipts])
    return "done", "BOM 草稿已就绪，请核实：\n" + "\n".join(
        f"{item['bom_number']}  https://erp.cnhitree.com/boms/{item['bom_id']}/edit" for item in receipts)


def perform(job, history, on_import_plan=None):
    import erp_draft
    from workbook_tools import prepare_job
    folder = JOBS / job["id"]
    actor = erp_draft.resolve_actor(corp_id=os.environ["BOM_CORP_ID"], wecom_user_id=OWNER)
    evidence = folder / "evidence.json"
    from task_draft import task_options
    if not evidence.exists():
        data = prepare_job(folder, file_paths(job), BACKEND)
        data["task_choices"] = task_options(actor)
        write_json(evidence, data)
    published = Path(os.environ.get("BOM_EVIDENCE", "/evidence")) / job["id"]
    published.mkdir(mode=0o750, exist_ok=True)
    if not (published / "evidence.json").exists():
        from shutil import copyfile
        staging = published / "evidence.tmp"
        copyfile(evidence, staging)
        staging.replace(published / "evidence.json")
    latest = history[-1] if history else {}
    answers, use_previous = decisions(folder, latest.get("text") if latest.get("source") == "本人私聊答复" else "")
    if "BOM_IMPORT_MCP_URL" in os.environ:
        from wecom_mcp import run
        outcome = run(actor, job, history, {"dialogue": history}, folder, published, file_paths(job), write_json,
                      on_import_plan=on_import_plan)
        if outcome is not None:
            return outcome
        # 新建生产任务仍由独立的任务录入器核对，禁止直接复用旧的 BOM 计划。
        use_previous = False
        on_import_plan = None
    plan_path = folder / "last-plan.json"
    if use_previous and plan_path.is_file():
        result = json.loads(plan_path.read_text())
    else:
        result = post("/run/bom-model/model.sock", "/analyze", {
            "job": job["id"], "context": {"dialogue": history},
        })
        if result["action"] != "unrelated":
            write_json(plan_path, result)
    try:
        return validate_plan(actor, result, job, history, answers)
    except Reread as exc:
        revised = post("/run/bom-model/model.sock", "/analyze", {
            "job": job["id"], "context": {"dialogue": history,
                                          "需重新核对的原表问题": str(exc)},
        })
        write_json(plan_path, revised)
        return validate_plan(actor, revised, job, history, answers)


def append_files(folder, paths, files, rollback):
    for index, (name, blob) in enumerate(files, start=len(paths)+1):
        sub = folder / str(index)
        sub.mkdir(mode=0o750)
        rollback.callback(sub.rmdir)
        target = sub / name
        rollback.callback(target.unlink, missing_ok=True)
        if isinstance(blob, Path):
            os.link(blob, target)
        else:
            target.write_bytes(blob)
        paths.append(str(target.relative_to(folder)))


def mentioned_jobs(rows, text):
    tokens = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{8}(?![0-9a-f])", text))
    return [row for row in rows if row["id"][:8] in tokens]


def begin(db, files, caption, *, event_id=None, destination=None, staged=None):
    waiting = db.execute("SELECT * FROM jobs WHERE state='waiting_file' ORDER BY rowid").fetchall()
    matches = mentioned_jobs(waiting, caption)
    fresh = re.search(r"(?:新建|另建|新开|另开|新版本|新任务|新导入|单独导入|重新导入|不同任务|另一个任务)", caption)
    signature = None
    if not staged and not fresh:
        identity = sorted((name, hashlib.sha256(blob).hexdigest()) for name, blob in files)
        signature = hashlib.sha256(json.dumps([caption.strip(), identity], ensure_ascii=False).encode()).hexdigest()
        if not waiting or (caption.strip() and not matches and not re.search(r"补表|补充", caption)):
            saved = db.execute("""SELECT j.id FROM upload_intents i JOIN jobs j ON j.id=i.job
                                  WHERE i.signature=? AND j.state='done' LIMIT 2""", (signature,)).fetchall()
            if len(saved) == 1:
                if event_id:
                    db.execute("INSERT INTO events(id,job) VALUES(?,?)", (event_id, saved[0]["id"]))
                    db.commit()
                return saved[0]["id"]
    target = destination
    if target is None and not fresh:
        if len(matches) == 1:
            target = matches[0]
        elif len(waiting) == 1 and not re.search(r"(?<![0-9a-f])[0-9a-f]{8}(?![0-9a-f])", caption):
            target = waiting[0]
    key = target["id"] if target else uuid.uuid4().hex
    folder = JOBS / key
    backups = []
    with ExitStack() as rollback:
        if target:
            paths, history = json.loads(target["files"]), json.loads(target["history"])
            history.append({"source": "补充附件", "text": caption})
        else:
            paths, history = [], [{"source": "上传说明", "text": caption}] if caption else []
            folder.mkdir(mode=0o750)
            rollback.callback(folder.rmdir)
        append_files(folder, paths, files, rollback)
        if target:
            caches = [folder / name for name in (
                "evidence.json", "last-plan.json", "choices.json", "confirmed.json", "mcp-preview.json")]
            caches.append(Path(os.environ.get("BOM_EVIDENCE", "/evidence")) / key / "evidence.json")
            for cache in caches:
                if cache.exists():
                    backup = cache.with_name(cache.name + "." + uuid.uuid4().hex)
                    cache.replace(backup)
                    rollback.callback(backup.replace, cache)
                    backups.append(backup)
            db.execute("UPDATE jobs SET files=?,history=?,state='new' WHERE id=?",
                       (json.dumps(paths), json.dumps(history), key))
        else:
            state, reply = "new", "已收到表格。"
            if waiting and not fresh:
                state = "waiting_target"
                reply = (f"附件 {key[:8]} 已保留。请回复「补表 {key[:8]} 导入编号」，候选编号为 "
                         + "、".join(row["id"][:8] for row in waiting) + f"。单独导入请回复「单独导入 {key[:8]}」。")
            db.execute("INSERT INTO jobs VALUES(?,?,?,?,?)", (key, json.dumps(paths), json.dumps(history), state, reply))
        if signature:
            db.execute("INSERT OR IGNORE INTO upload_intents VALUES(?,?)", (key, signature))
        if staged:
            db.execute("INSERT OR IGNORE INTO upload_intents SELECT ?,signature FROM upload_intents WHERE job=?", (key, staged))
            db.execute("UPDATE jobs SET state='attached' WHERE id=?", (staged,))
        if event_id:
            db.execute("INSERT INTO events(id,job) VALUES(?,?)", (event_id, key))
        db.commit()
        rollback.pop_all()
    for backup in backups:
        backup.unlink()
    return key


def deliver(path, data):
    message = data.get("message_id")
    if not isinstance(message, str) or not message or len(message) > 256:
        raise ValueError("企微消息编号缺失。")
    ident = hashlib.sha256(message.encode()).hexdigest()
    text = str(data.get("text", "")).strip()
    with database() as db:
        recorded = db.execute("SELECT response FROM events WHERE id=?", (ident,)).fetchone()
        if recorded and recorded["response"]:
            return json.loads(recorded["response"])
        if path == "/clarify" and text in STATUS_WORDS:
            latest = db.execute("""SELECT j.reply FROM events e JOIN jobs j ON j.id=e.job
                                   WHERE (e.response IS NULL OR json_extract(e.response,'$.handled')=1)
                                   AND j.state!='attached' ORDER BY e.rowid DESC LIMIT 1""").fetchone()
            if not latest:
                latest = db.execute("SELECT reply FROM jobs WHERE state!='attached' ORDER BY rowid DESC LIMIT 1").fetchone()
            return {"handled": True, "reply": latest["reply"] if latest else "还没有收到你的导入表格。"}
        if path == "/clarify" and LOCK.locked() and not recorded:
            if text in RETRY_WORDS:
                return {"handled": True, "reply": "服务器正在读取这次资料。"}
            active = db.execute("SELECT id FROM jobs WHERE state IN ('new','waiting','waiting_file','retry','waiting_target')").fetchall()
            if not mentioned_jobs(active, text) and not re.match(r"^(?:选\s*\d|数量说明\d|另建版本\s*\d)", text):
                return {"handled": False, "reply": ""}
    with LOCK, database() as db:
        event = db.execute("SELECT * FROM events WHERE id=?", (ident,)).fetchone()
        if event and event["response"]:
            return json.loads(event["response"])
        if event:
            key = event["job"]
        elif path == "/submit":
            key = begin(db, data["files"], data.get("caption", ""), event_id=ident)
        else:
            assign = re.fullmatch(r"补表\s+([0-9a-f]{8})\s+([0-9a-f]{8})|单独导入\s+([0-9a-f]{8})", text)
            if assign:
                pending = db.execute("SELECT * FROM jobs WHERE state='waiting_target' AND substr(id,1,8)=?",
                                     (assign[1] or assign[3],)).fetchall()
                if len(pending) != 1:
                    return {"handled": True, "reply": "没有找到该编号的待分配附件，请核对附件编号。"}
                source = pending[0]
                if assign[3]:
                    key = source["id"]
                    db.execute("UPDATE jobs SET state='new' WHERE id=?", (key,))
                else:
                    dest = db.execute("SELECT * FROM jobs WHERE state='waiting_file' AND substr(id,1,8)=?", (assign[2],)).fetchall()
                    if len(dest) != 1:
                        return {"handled": True, "reply": "没有找到该编号的待补表导入，请核对导入编号。"}
                    caption = next((v["text"] for v in json.loads(source["history"]) if v["source"] == "上传说明"), "")
                    key = begin(db, [(p.name, p) for p in file_paths(source)], caption, event_id=ident,
                                destination=dest[0], staged=source["id"])
            else:
                active = db.execute("SELECT id FROM jobs WHERE state IN ('new','waiting','waiting_file','retry') ORDER BY rowid DESC").fetchall()
                selected = mentioned_jobs(active, text)
                if len(selected) == 1:
                    short = selected[0]["id"][:8]
                    key = selected[0]["id"]
                    text = re.sub(r"^(?:导入\s*)?" + short + r"[\s，,：:]*", "", text)
                elif re.match(r"^(?:导入\s*)?[0-9a-f]{8}(?![0-9a-f])", text):
                    return {"handled": True, "reply": "该编号没有待处理的答复，请核对导入编号。"}
                elif len(active) == 1:
                    key = active[0]["id"]
                elif active and (selected or text in RETRY_WORDS or re.match(r"^(?:导入|补表|选\s*\d|数量说明|另建版本)", text)):
                    return {"handled": True, "reply": "请带上对应导入编号回复：" + "、".join(x["id"][:8] for x in active)}
                else:
                    return {"handled": False, "reply": ""}
            db.execute("INSERT OR IGNORE INTO events(id,job) VALUES(?,?)", (ident, key))
            db.commit()
        job = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
        if job["state"] in ("done", "waiting_target"):
            result = {"handled": True, "reply": job["reply"]}
            db.execute("UPDATE events SET response=? WHERE id=?", (json.dumps(result), ident))
            return result
        history = json.loads(job["history"])
        if path == "/clarify" and text not in RETRY_WORDS and not re.fullmatch(r"(?:补表|单独导入) [0-9a-f ]+", text):
            history.append({"source": "本人私聊答复", "text": text})
        try:
            state, reply = perform(job, history)
        except Exception as exc:
            from rest_framework.exceptions import APIException
            if isinstance(exc, APIException):
                from task_draft import errors_text
                reply, state = errors_text(exc.detail), "waiting"
            elif isinstance(exc, (ValueError, RuntimeError)):
                reply, state = str(exc), "retry"
            else:
                print("import job failed", key, type(exc).__name__, flush=True)
                reply, state = "本次导入未完成。表格已保留，请回复「重试导入」。", "retry"
        if state == "unrelated" and path == "/submit":
            state, reply = "waiting", "这份工作簿已保留。请说明要导入的生产任务或 BOM。"
        if state == "unrelated":
            result = {"handled": False, "reply": ""}
        else:
            reply = f"导入 {key[:8]}\n{reply}"
            history.append({"source": "ERP 或 Codex", "text": reply})
            db.execute("UPDATE jobs SET state=?,reply=?,history=? WHERE id=?", (state, reply, json.dumps(history), key))
            result = {"handled": True, "reply": reply}
        db.execute("UPDATE events SET response=? WHERE id=?", (json.dumps(result), ident))
        return result


if __name__ == "__main__":
    sys.path.insert(0, str(BACKEND))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    os.umask(0o027)
    initialize()
    listen("/run/bom-private/import.sock", deliver, expected_uid=23143, decode=decode)
