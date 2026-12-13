from hashlib import sha256

from django.db.models import Q
from django.db.models.functions import Lower, Now

from apps.organizations.models import EmployeeOrganizationAssignment
from apps.core.api.concurrency import etag_for_instance
from .models import WeComBinding, WeComJournalDay
from .selectors import config_etag


def saved_day(config, date, *, kind=WeComJournalDay.SUBMISSION):
    return WeComJournalDay.objects.filter(
        corp_id=config.corp_id, agent_id=config.agent_id, report_date=date, kind=kind,
    ).first()


def day_etag(config, date, day):
    version = etag_for_instance(day) if day else "missing"
    key = f"{config.corp_id}:{config.agent_id}:{config_etag(config)}:{date.isoformat()}:{version}"
    return f'"{sha256(key.encode()).hexdigest()}"'


def member_directory(corp_id, user_ids):
    people = WeComBinding.objects.filter(corp_id=corp_id).alias(
        normalized_id=Lower("user_id"),
    ).filter(normalized_id__in={uid.lower() for uid in user_ids}).select_related("employee")
    members = {p.user_id.lower(): p for p in people}
    assignments = EmployeeOrganizationAssignment.objects.filter(
        employee_id__in=[p.employee_id for p in members.values()], effective_from__lte=Now(),
        organization_unit__status="ACTIVE", organization_unit__archived_at__isnull=True,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gt=Now())).order_by("-is_primary", "organization_unit__unit_name")
    departments = {}
    for employee_id, name in assignments.values_list("employee_id", "organization_unit__unit_name"):
        departments.setdefault(employee_id, []).append(name)
    return {uid: (p.employee.display_name or p.member_name,
                  departments.get(p.employee_id) or [row["name"] for row in p.department_snapshot or [] if row.get("name")])
            for uid, p in members.items()}


def journal_page(client, date, cursor):
    records, next_cursor = client.records(date, cursor)
    directory = member_directory(client.corp_id, [row["user_id"] for row in records])
    for record in records:
        uid = record.pop("user_id")
        record["author"], record["departments"] = directory.get(uid.lower(), (uid, []))
    return {"data": records, "next_cursor": next_cursor}


def journal_statistics(client, date, template_id):
    cycles = client.statistics(date, template_id)
    groups = ("submitted", "missing", "late")
    directory = member_directory(client.corp_id, [uid for cycle in cycles for key in groups for uid in cycle[key]])
    for cycle in cycles:
        for key in groups:
            cycle[key] = [directory.get(uid.lower(), (uid, []))[0] for uid in cycle[key]]
    return {"data": cycles}
