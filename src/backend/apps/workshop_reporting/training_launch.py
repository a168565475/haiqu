"""Transfer an explicitly authorized learner into the local, separate ERP service."""
import os
import secrets
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.core import signing
from django.http import HttpResponseRedirect
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .training import sample_path


WORKSHOPS = ("METAL", "SEWING", "ASSEMBLY")
FIRST_PORT = 18771


def launch_key():
    key_path = (Path("/run/training-campaign/native-launch.key") if getattr(settings, "WORKSHOP_TRAINING_RUNNER", False)
                else sample_path().with_name("native-launch.key"))
    try:
        return key_path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        if getattr(settings, "WORKSHOP_TRAINING_RUNNER", False):
            raise
    key_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return key_path.read_text(encoding="ascii").strip()
    with os.fdopen(fd, "w", encoding="ascii") as stream:
        value = secrets.token_hex(48)
        stream.write(value)
    return value


def sign_grant(payload, purpose):
    return signing.dumps(payload, key=launch_key(), salt="workshop-native-" + purpose)


def unsign_grant(value, purpose, age):
    return signing.loads(value, key=launch_key(), fallback_keys=[], salt="workshop-native-" + purpose, max_age=age)


def local_training_host(request):
    host = urlsplit("//" + request.get_host()).hostname
    return host if settings.DEBUG and host in {"localhost", "127.0.0.1", "::1"} else None


def start_real_pages(request, campaign, member, device, preview):
    host = local_training_host(request)
    if not host:
        raise NotFound("真实页面练习仅在本机开放。")
    from .training_database import ensure_live_seat
    member_pk = next(pk for pk, item in campaign["members"].items() if item is member)
    category = member["training"]["workshop"]
    dbname = ensure_live_seat(category, member_pk, preview=preview, reset=preview)
    port = FIRST_PORT + WORKSHOPS.index(category) + (3 if preview else 0)
    nonce = secrets.token_urlsafe(20)
    payload = {"database": dbname, "workshop": category, "member": member_pk, "preview": preview, "device": device,
               "taskNumber": member["training"]["taskNumber"], "nonce": nonce, "port": port,
               "exitUrl": ("http://localhost:8080/settings/workshop-training" if preview else
                           "http://localhost:8082/m/" if device == "mobile" else "http://localhost:8080/")}
    ticket = sign_grant(payload, "entry")
    host = "[" + host + "]" if host == "::1" else host
    url = f"http://{host}:{port}/__training__/enter#" + urlencode({"ticket": ticket})
    return Response({"url": url}) if request.query_params.get("native") == "1" else HttpResponseRedirect(url)
