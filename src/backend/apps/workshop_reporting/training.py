"""The single private course file owns its roster, warehouse baseline and learner progress."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection, transaction
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.core.api.concurrency import PreconditionFailed, PreconditionRequired
from apps.core.api.exceptions import Conflict
from apps.core.auth import active_employee_for

from .employee_assignment_services import assignment_access_denial
from .selectors import allowed_workshop_ids
from .training_answers import validate_lesson_result
from .training_snapshot import build_snapshot, eligible_directors


REQUIRES = {"wage": (), "issue": (), "report": ("wage",), "assign": ("wage",),
            "employee": ("assign",), "review": ("employee",), "semi": ("issue", "report"),
            "finished": ("issue", "report"), "cutting-wage": (), "cutting-receipt": ("issue", "cutting-wage")}


def sample_path():
    # MEDIA_ROOT is a private persistent volume. No BusinessFile record or media URL is issued.
    return Path(settings.MEDIA_ROOT) / "workshop-guidance" / "campaign.json"


def read_campaign():
    try:
        with sample_path().open(encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return None


def write_campaign(campaign):
    path = sample_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with tmp:
            json.dump(campaign, tmp, ensure_ascii=False, separators=(",", ":"))
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


@contextmanager
def exclusive_campaign():
    # Independent API workers and the management command update the same file.
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(20261130, 17)")
        yield


def new_revision():
    return f'"{uuid4().hex}"'


def create_campaign(task_number, employee_codes):
    with exclusive_campaign():
        if read_campaign() is not None:
            raise CommandError("练习副本已存在。")
        members = build_snapshot(task_number, employee_codes)
        for member in members.values():
            member["rev"] = new_revision()
        campaign = {"etag": new_revision(), "members": members}
        write_campaign(campaign)
        return campaign


def match_revision(expected, current):
    if not expected:
        raise PreconditionRequired()
    if current != expected:
        raise PreconditionFailed()


def delete_campaign(revision):
    with exclusive_campaign():
        campaign = read_campaign()
        if campaign is None:
            raise NotFound("练习副本不存在。")
        from .training_database import remove_training_databases
        remove_training_databases(campaign, revision)
        sample_path().unlink()


def training_member(request, campaign):
    employee = active_employee_for(request.user)
    ctx = getattr(request, "_identity_context", None)
    if not campaign or not employee or (ctx and ctx.control and ctx.control.get("active")):
        return None
    member = campaign["members"].get(str(employee.pk))
    if not member or member["user"] != request.user.pk:
        return None
    category = member["training"]["workshop"]
    request.employee = employee
    if not eligible_directors(category).filter(pk=employee.pk).exists() or assignment_access_denial(request, category, manage=True):
        return None
    workshops = allowed_workshop_ids(request, for_work_reports=True)
    return member if workshops is None or employee.workshop_id in workshops else None


def required_member(request, campaign):
    if campaign is None:
        raise NotFound("训练已结束或尚未准备。")
    member = training_member(request, campaign)
    if not member:
        raise PermissionDenied("当前账号未开通本次车间训练。")
    return member


def progress(member):
    return {"rev": member["rev"], "completed": member["completed"]}


def save_lesson(request, lesson, answers, revision):
    with exclusive_campaign():
        campaign = read_campaign()
        member = required_member(request, campaign)
        match_revision(revision, member["rev"])
        category = member["training"]["workshop"]
        if ((lesson.startswith("cutting-") and category != "SEWING") or
                (lesson == "semi" and category == "ASSEMBLY") or (lesson == "finished" and category != "ASSEMBLY")):
            raise PermissionDenied("这门课不属于你的车间。")
        if any(required not in member["completed"] for required in REQUIRES[lesson]):
            raise Conflict("请先完成前面的练习，再继续这一课。")
        if lesson not in member["completed"]:
            validate_lesson_result(lesson, answers, member["training"])
            member["completed"][lesson] = answers
            member["rev"] = new_revision()
            campaign["etag"] = new_revision()
            write_campaign(campaign)
        return progress(member)
