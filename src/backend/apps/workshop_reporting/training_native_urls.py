import hashlib
import json
import os
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from django.core import signing

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.db import connection, transaction
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.middleware.csrf import get_token
from django.urls import include, path, re_path
from django.utils import timezone
from django.utils.html import json_script
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.http import require_POST
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.core.api.exceptions import Conflict
from apps.outsourcing.material_flow import lock_request
from . import punch_reports
from .api.punch_reports import PunchReportInput
from .training_database import resolve_training_actors
from .training_launch import unsign_grant
from .training_auto_workers import complete_employee_reports
from .training_auto_approvals import complete_approval
from .training_input_readiness import prepare_training_issue_materials
from .training_receipt_readiness import ensure_receipt_ready


ASSETS = Path("/opt/training-ui")
LESSONS = {"wage", "cutting-wage", "issue", "report", "assign", "employee", "review", "semi", "cutting-receipt", "finished"}
APPROVAL_LESSONS = {"wage", "cutting-wage", "issue", "semi", "cutting-receipt", "finished"}


def campaign_data():
    # The mounted roster/snapshot is read-only. No ORM call is made against the ordinary ERP.
    snapshot = json.loads(Path("/run/training-campaign/campaign.json").read_text(encoding="utf8"))
    return snapshot


def current(request):
    if not request.user.is_authenticated:
        raise Http404
    seat = request.session.get("hq_training")
    if not seat or seat["database"] != connection.settings_dict["NAME"]:
        raise Http404
    return seat


def read_progress():
    with connection.cursor() as cursor:
        cursor.execute("SELECT course_id FROM hq_training_course_completion ORDER BY completed_at")
        return [r[0] for r in cursor.fetchall()]


def sign_in_actor(request, seat, role):
    actor = resolve_training_actors(seat["workshop"])[role]
    request.session.flush()
    user = get_user_model().objects.get(pk=actor["userId"], is_active=True)
    login(request, user, backend="apps.core.auth.ErpModelBackend")
    request.session["hq_training"] = {**seat, "role": role}
    # ERP's identity middleware verifies the persisted login before the response leaves the view.
    request.session.save()
    get_token(request)


def practice_home(seat):
    if seat["device"] == "mobile":
        return "/m/wage-schemes"
    return {"METAL": "/workshop/plans/metalworking", "SEWING": "/workshop/plans/sewing",
            "ASSEMBLY": "/workshop/plans/assembly"}[seat["workshop"]]


@require_POST
def join(request):
    try:
        body = json.loads(request.body)
        grant = unsign_grant(body["ticket"], "entry", 120)
    except (signing.BadSignature, KeyError, ValueError, TypeError):
        raise Http404
    if grant["database"] != connection.settings_dict["NAME"] or grant["port"] != int(os.environ["HQ_TRAINING_PORT"]):
        raise Http404
    campaign = campaign_data()
    if campaign["members"].get(grant["member"], {}).get("training", {}).get("workshop") != grant["workshop"]:
        raise Http404
    sign_in_actor(request, grant, "director")
    return JsonResponse({"path": practice_home(grant)})


@require_POST
@csrf_protect
def switch_role(request):
    seat = current(request)
    try:
        role = json.loads(request.body)["role"]
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"detail": "请选择练习角色。"}, status=400)
    if role != "director":
        raise Http404
    if seat["role"] != "director":
        sign_in_actor(request, seat, role)
    return JsonResponse({"role": role, "path": practice_home(seat)})


class CourseCompletionInput(serializers.Serializer):
    id = serializers.ChoiceField(choices=sorted(LESSONS))
    object_id = serializers.UUIDField(required=False)


class CoursePreparationInput(serializers.Serializer):
    id = serializers.ChoiceField(choices=("issue", "semi", "cutting-receipt", "finished"))


@api_view(["POST"])
@transaction.atomic
def prepare_course(request):
    seat = current(request)
    form = CoursePreparationInput(data=request.data)
    form.is_valid(raise_exception=True)
    course = form.validated_data["id"]
    director = resolve_training_actors(seat["workshop"])["director"]
    if seat["role"] != "director" or str(request.user.pk) != str(director["userId"]):
        raise PermissionDenied("请从本人的练习入口进入。")
    lock_request("training_prepare", seat["database"])
    completed = set(read_progress())
    prepared = False
    if course not in completed:
        if course == "issue":
            prepared = prepare_training_issue_materials(seat)
        else:
            required = {"issue", "cutting-wage" if course == "cutting-receipt" else "report"}
            if not required.issubset(completed):
                raise Conflict("请先完成本项前面的练习。")
            prepared = ensure_receipt_ready(request, seat, course)
    return Response({"prepared": prepared})


@api_view(["POST"])
@transaction.atomic
def record_course(request):
    seat = current(request)
    if seat["role"] != "director":
        raise PermissionDenied("请先回到主管练习。")
    payload = CourseCompletionInput(data=request.data)
    payload.is_valid(raise_exception=True)
    course = payload.validated_data["id"]
    message = ""
    mark = [course]
    if course in APPROVAL_LESSONS:
        message = complete_approval(seat, course, payload.validated_data.get("object_id"))
    elif course in {"assign", "employee"}:
        message = complete_employee_reports(seat)
        mark = ["assign", "employee"]
    with connection.cursor() as cursor:
        cursor.executemany("INSERT INTO hq_training_course_completion(course_id) VALUES (%s) ON CONFLICT DO NOTHING",
                           [(key,) for key in mark])
    return Response({"completed": read_progress(), "message": message})


class PracticeReportInput(serializers.Serializer):
    client_request_id = serializers.UUIDField()
    report_lines = PunchReportInput(many=True, allow_empty=False)


@api_view(["GET", "POST"])
def employee_punch(request):
    seat = current(request)
    if seat["role"] not in {"worker-a", "worker-b"}:
        raise PermissionDenied()
    from apps.core.auth import active_employee_for
    employee = active_employee_for(request.user)
    today = timezone.localdate()
    rows = punch_reports.personal_assignments(employee, today)
    etag = '"' + hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest() + '"'
    if request.method == "GET":
        return Response({"data": {"assignments": rows, "etag": etag}}, headers={"ETag": etag})
    if request.headers.get("If-Match") != etag:
        return Response({"detail":"派工已变更，请重新打开数量框。"}, status=412)
    payload = PracticeReportInput(data=request.data)
    payload.is_valid(raise_exception=True)
    prepared = punch_reports.validate_punch_rows(rows, payload.validated_data["report_lines"])
    punch_id = uuid5(NAMESPACE_URL, f'{employee.pk}/{payload.validated_data["client_request_id"]}')
    punch_reports.save_punch_rows(employee, today, punch_id, prepared)
    return Response({"data": {"count": len(prepared)}})


def app(request, route=""):
    seat = current(request)
    mobile = route == "m" or route.startswith("m/")
    root = ASSETS / ("mobile" if mobile else "desktop")
    path_in_app = route.removeprefix("m/") if mobile else route
    if path_in_app.startswith("assets/") or "." in Path(path_in_app).name:
        file = (root / path_in_app).resolve()
        if not file.is_relative_to(root) or not file.is_file():
            raise Http404
        return FileResponse(file.open("rb"))
    if seat["role"] != "director":
        sign_in_actor(request, seat, "director")
        return HttpResponseRedirect(practice_home(seat))
    if route == "__training__/handoff" or route.startswith("m/attendance/"):
        return HttpResponseRedirect(practice_home(seat))
    member = campaign_data()["members"].get(seat["member"])
    if not member:
        raise Http404
    data = member["training"]
    ctx = {**{key: seat[key] for key in ("workshop", "device", "preview", "taskNumber", "exitUrl", "role", "nonce")},
           "actors": resolve_training_actors(seat["workshop"]), "lessonData": data,
           "crafts": data["crafts"], "completed": read_progress(), "csrfCookieName": settings.CSRF_COOKIE_NAME}
    script = (str(json_script(ctx,"hq-seat")) + "<script>window.__HQ_TRAINING__=JSON.parse(document.getElementById('hq-seat').textContent)</script>"
              '<link rel="stylesheet" href="/__training__/coach.css"><script src="/__training__/coach.js"></script>')
    return HttpResponse((root/"index.html").read_text(encoding="utf8").replace("<head>", "<head>"+script, 1))


def unavailable(request, *args, **kwargs):
    return JsonResponse({"detail":"这项操作未接入车间练习。"}, status=403)


urlpatterns = [
    path("__training__/join", csrf_exempt(join)),  # short-lived signed grant, before any seat login
    path("__training__/role/", switch_role), path("__training__/complete/", record_course),
    path("__training__/prepare/", prepare_course),
    path("api/workshop-training/employee-punch/", employee_punch),
    path("api/workshop-training/", lambda request: JsonResponse({"available": False})),
    re_path(r"^api/(?:auth/(?!me/)|v1/(?:wecom|attendance|codex|ai-|email)|workshop-training/)", unavailable),
    path("api/v1/workshop-mobile/",include("apps.workshop_mobile.urls")),
    path("api/",include("apps.core.urls")),
    re_path(r"^api/.*$", unavailable), re_path(r"^(?P<route>.*)$", app),
]
