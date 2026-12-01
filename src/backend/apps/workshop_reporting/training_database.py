"""Provision only labelled databases belonging to this practice course. Business endpoints use their normal Django models."""

from contextlib import ExitStack, closing, contextmanager
from hashlib import sha256
import logging
from re import fullmatch
from threading import Thread
from time import time
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection

from .training import exclusive_campaign, match_revision, read_campaign, write_campaign
from .training_snapshot import DIRECTORS


BASE = "haiqu_training_26170_base"
PREFIX = "haiqu_training_26170_"
OWNER = "haiqu:workshop-training:26170:v1:"
PREVIEW_LIFETIME = 43200  # Matches the launch cookie's lifetime.


def private_connection(name):
    conf = settings.DATABASES["default"]
    from .training_launch import public_training_origin

    if public_training_origin():
        import os

        host = "workshop-training-postgres"
        if conf["HOST"] == host:
            raise CommandError("练习库连接不能作为 ERP 的正式库连接。")
        user = os.environ.get("HQ_TRAINING_POSTGRES_USER")
        password = os.environ.get("HQ_TRAINING_POSTGRES_PASSWORD")
        if not (user and password):
            raise CommandError("独立练习数据库尚未配置。")
        conf = {"HOST": host, "PORT": 5432, "USER": user, "PASSWORD": password}
    elif not settings.DEBUG or conf["HOST"] not in {"postgres", "localhost", "127.0.0.1", "::1"}:
        raise CommandError("真实页面训练需要独立练习 PostgreSQL。")
    return psycopg.connect(dbname=name, host=conf["HOST"], port=conf["PORT"], user=conf["USER"],
                           password=conf["PASSWORD"], autocommit=True, application_name="workshop-training-provision")


def label(db, name):
    row = db.execute("SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=%s", [name]).fetchone()
    return row[0] or "" if row else None


def create(db, name, template, mark):
    db.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(name), sql.Identifier(template)))
    db.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(name), sql.Literal(OWNER + mark)))


@contextmanager
def provisioning(workshop=None):
    if connection.settings_dict["NAME"] != "haiqu_erp":
        raise CommandError("只能从创建课程的本机开发库管理练习席位。")
    with closing(private_connection("postgres")) as db:
        if workshop:
            db.execute("SELECT pg_advisory_lock_shared(20261130, 74)")
            db.execute("SELECT pg_advisory_lock(20261130,%s)", [75 + list(DIRECTORS).index(workshop)])
        else:
            db.execute("SELECT pg_advisory_lock(20261130, 74)")
        yield db


def initialize_base():
    with exclusive_campaign(), provisioning() as db:
        campaign = read_campaign()
        if (not campaign or {m["training"]["workshop"] for m in campaign["members"].values()} != set(DIRECTORS)
                or {m["training"]["taskNumber"] for m in campaign["members"].values()} != {"HT26170"}):
            raise CommandError("请先创建 HT26170 的课程副本。")
        if label(db, BASE) is not None:
            raise CommandError("基准库名称已存在，拒绝覆盖。")
        create(db, BASE, "template0", "building")
        campaign["nativeDatabase"] = BASE
        write_campaign(campaign)


def populate_base():
    from .training_database_seed import populate
    with provisioning() as db:
        if label(db, BASE) != OWNER + "building":
            raise CommandError("只可装入已登记、尚未就绪的训练基准库。")
        with closing(private_connection(BASE)) as target:
            if target.execute("SELECT count(*) FROM production_task").fetchone()[0]:
                raise CommandError("基准库已有订单，拒绝重复装入。")
            campaign = read_campaign()
            if not campaign or {m["training"]["taskNumber"] for m in campaign["members"].values()} != {"HT26170"}:
                raise CommandError("没有本机 HT26170 课程副本。")
            with target.transaction():
                populate(target, campaign)
        db.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(BASE), sql.Literal(OWNER + "base")))


def ready_identity(workshop):
    return "ready_" + workshop.lower()


def prepare_preview(workshop, *, required=False):
    ready = ready_identity(workshop)
    with provisioning(workshop) as db:
        if label(db, BASE) != OWNER + "base":
            if required:
                raise CommandError("请先准备本机训练基准库。")
            return
        mark = label(db, PREFIX + ready)
        if mark is None:
            create(db, PREFIX + ready, BASE, ready)
        elif mark != OWNER + ready:
            raise CommandError("预热库名称被其他库使用。")
        rows = db.execute("SELECT datname FROM pg_database WHERE shobj_description(oid,'pg_database')=%s",
                          [OWNER + "preview_" + workshop.lower()]).fetchall()
        for old, in rows:
            suffix = old.rsplit("_", 2)
            # Legacy previews have no timestamp and are removed only by explicit course deletion.
            if not (len(suffix) == 3 and fullmatch(r"[0-9]{10}", suffix[1])
                    and int(suffix[1]) + PREVIEW_LIFETIME + 120 < time()):
                continue
            try:
                drop_owned(db, old)
            except psycopg.errors.ObjectInUse:
                continue


def replenish_preview(workshop):
    try:
        prepare_preview(workshop)
    except (psycopg.Error, CommandError):
        logging.getLogger(__name__).exception("无法预热 %s 的本机训练副本。下次从基准库创建。", workshop)


def ensure_live_seat(workshop, employee_pk, preview=False, reset=False, *, replenish=True):
    campaign = read_campaign()
    member = (campaign or {}).get("members", {}).get(str(employee_pk))
    if not member or member["training"]["workshop"] != workshop or workshop not in DIRECTORS:
        raise CommandError("没有此车间的本人练习资格。")
    owner = ("preview_" + workshop.lower()) if preview else UUID(str(employee_pk)).hex
    if reset and not preview:
        raise CommandError("个人学习库不允许通过预览重置。")
    with provisioning(workshop) as db:
        if label(db, BASE) != OWNER + "base":
            raise CommandError("本机教学基准库尚未准备。")
        if preview:
            rows = db.execute("SELECT datname FROM pg_database WHERE shobj_description(oid,'pg_database')=%s "
                              "ORDER BY oid DESC", [OWNER + owner]).fetchall()
            if rows and not reset:
                return rows[0][0]
            name = f"{PREFIX}{owner}_{int(time())}_{uuid4().hex[:8]}"
        else:
            name = PREFIX + owner
            mark = label(db, name)
            if mark == OWNER + owner:
                return name
            if mark is not None:
                raise CommandError("个人训练库名称冲突。")
        ready = ready_identity(workshop)
        if preview and label(db, PREFIX + ready) == OWNER + ready:
            with db.transaction():
                db.execute(sql.SQL("ALTER DATABASE {} RENAME TO {}").format(sql.Identifier(PREFIX + ready), sql.Identifier(name)))
                db.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(name), sql.Literal(OWNER + owner)))
        else:
            create(db, name, BASE, owner)
    if preview and replenish:
        Thread(target=replenish_preview, args=(workshop,), daemon=True).start()
    return name


def owns_name(name, mark):
    if not mark or not mark.startswith(OWNER):
        return False
    identity = mark.removeprefix(OWNER)
    if identity in {"building", "base"}:
        return name == BASE
    if identity in {ready_identity(category) for category in DIRECTORS}:
        return name == PREFIX + identity
    if identity in {"preview_" + category.lower() for category in DIRECTORS}:
        start = PREFIX + identity + "_"
        return name.startswith(start) and bool(fullmatch(r"[0-9a-f]{12}|[0-9]{10}_[0-9a-f]{8}", name[len(start):]))
    return bool(fullmatch(r"[0-9a-f]{32}", identity)) and name == PREFIX + identity


def drop_owned(db, name):
    if not owns_name(name, label(db, name)):
        raise CommandError("数据库不是本课程创建的专用数据库。")
    # PostgreSQL refuses to drop an in-use database. Never terminate another request.
    db.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@contextmanager
def member_connections(control, campaign):
    with ExitStack() as stack:
        seats = {}
        for member in sorted(campaign["members"]):
            owner = UUID(member).hex
            name = PREFIX + owner
            if label(control, name) == OWNER + owner:
                seats[member] = stack.enter_context(closing(private_connection(name)))
        yield seats


def course_revision(campaign, seats):
    digest = sha256(campaign["etag"].encode())
    for member, db in seats.items():
        for course, time in db.execute("SELECT course_id,completed_at FROM hq_training_course_completion ORDER BY course_id"):
            digest.update(f"{member}:{course}:{time.isoformat()}".encode())
    return '"' + digest.hexdigest() + '"'


def management_revision(campaign):
    if campaign.get("nativeDatabase") != BASE:
        return campaign["etag"]
    with closing(private_connection("postgres")) as control, member_connections(control, campaign) as seats:
        return course_revision(campaign, seats)


def remove_training_databases(campaign, revision):
    from apps.core.api.exceptions import Conflict
    # Only the owning private campaign can delete this set. Test databases use their own fixtures.
    if campaign.get("nativeDatabase") != BASE:
        match_revision(revision, campaign["etag"])
        return
    if connection.settings_dict["NAME"] != "haiqu_erp":
        raise CommandError("请从创建此训练库的本机开发服务操作。")
    with provisioning() as db:
        rows = db.execute("SELECT datname FROM pg_database WHERE left(shobj_description(oid,'pg_database'),%s)=%s",
                          [len(OWNER), OWNER]).fetchall()
        names = [name for name, in rows]
        owners = {"base", "building"} | {ready_identity(shop) for shop in DIRECTORS} | {"preview_" + shop.lower() for shop in DIRECTORS} | {
            UUID(pk).hex for pk in campaign["members"]}
        marks = {name: label(db, name) for name in names}
        if any(not owns_name(name, mark) or mark.removeprefix(OWNER) not in owners for name, mark in marks.items()):
            raise Conflict("训练库登记与本次课程的三位主管不匹配，请核对后重试。")
        frozen = []
        try:
            with member_connections(db, campaign) as seats:
                # Close admission before the last revision check. A request already in progress keeps all seats intact.
                for name in names:
                    db.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(sql.Identifier(name)))
                    frozen.append(name)
                readers = [seat.info.backend_pid for seat in seats.values()]
                if db.execute("SELECT 1 FROM pg_stat_activity WHERE datname=ANY(%s) AND NOT (pid=ANY(%s::int[]))",
                              [names, readers]).fetchone():
                    raise Conflict("训练页面还有连接，请先退出训练再删除。")
                match_revision(revision, course_revision(campaign, seats))
            for name in sorted(names, key=lambda n: n == BASE):
                drop_owned(db, name)
        finally:
            for name in frozen:
                if owns_name(name, label(db, name)):
                    db.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(sql.Identifier(name)))


def resolve_training_actors(workshop):
    from apps.organizations.models import Employee
    if workshop not in DIRECTORS:
        raise ValueError("未知车间。")
    with connection.cursor() as cur:
        cur.execute("SELECT current_database(), shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()")
        dbname, mark = cur.fetchone()
    if not dbname.startswith(PREFIX) or not mark or not mark.startswith(OWNER):
        raise CommandError("训练身份只能从独立教学库读取。")
    codes = {"director": f"TRAIN-{workshop}-DIRECTOR", "approver": "TRAIN-APPROVER", "warehouse": "TRAIN-WAREHOUSE",
             "worker-a": f"TRAIN-{workshop}-A", "worker-b": f"TRAIN-{workshop}-B",
             "reporter-c": f"TRAIN-{workshop}-C", "reporter-d": f"TRAIN-{workshop}-D"}
    people = Employee.objects.filter(employee_code__in=codes.values()).in_bulk(field_name="employee_code")
    return {role: {"userId": people[code].user_id, "employeeId": str(people[code].pk), "name": people[code].display_name}
            for role, code in codes.items()}
