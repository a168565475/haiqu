"""Copy the selected order's dependencies. The source transaction is read only."""

import json
from collections import defaultdict
from contextlib import closing
from uuid import uuid4

from django.conf import settings
from django.core.management.base import CommandError
from psycopg import sql
from psycopg.types.json import Jsonb

from .training_database import private_connection
from .training_snapshot import DIRECTORS


MASTER = {
    "organization_unit", "workshop_config_workshop", "workshop_config_craft", "auth_group", "auth_permission",
    "django_content_type", "raw_material_information", "material_catalog", "inventory_warehouse",
    "inventory_warehouse_zone", "inventory_warehouse_location", "product_information", "product_catalog",
    "product_catalog_name", "product_catalog_category",
}
WORKERS = {"METAL": ("金工车间", "金工"), "SEWING": ("缝纫车间", "缝纫"), "ASSEMBLY": ("装配车间", "装配")}


class OrderRows:
    def __init__(self, source):
        self.db = source
        self.rows = defaultdict(dict)
        self.cols = defaultdict(list)
        self.refs = defaultdict(list)
        for table, col in source.execute("""
                SELECT c.relname,a.attname FROM pg_class c JOIN pg_attribute a ON a.attrelid=c.oid
                WHERE c.relnamespace='public'::regnamespace AND c.relkind='r' AND a.attnum>0
                AND NOT a.attisdropped AND a.attgenerated='' ORDER BY c.relname,a.attnum"""):
            self.cols[table].append(col)
        for table, col, other, required in source.execute("""
                SELECT c.relname,a.attname,t.relname,a.attnotnull FROM pg_constraint f
                JOIN pg_class c ON c.oid=f.conrelid JOIN pg_class t ON t.oid=f.confrelid
                JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=f.conkey[1]
                WHERE f.contype='f' AND c.relnamespace='public'::regnamespace"""):
            self.refs[table].append((col, other, required))

    def add(self, table, where="TRUE", args=()):
        cols = self.cols[table]
        fields = sql.SQL(",").join(sql.SQL("{}::text").format(sql.Identifier(c)) for c in cols)
        query = sql.SQL("SELECT {} FROM {} WHERE ").format(fields, sql.Identifier(table)) + sql.SQL(where)
        for values in self.db.execute(query, args):
            row = dict(zip(cols, values))
            self.rows[table].setdefault(row["id"], row)

    def values(self, table, field):
        return {row[field] for row in self.rows[table].values() if row[field] is not None}

    def matching(self, table, field, values, extra="TRUE"):
        if values:
            self.add(table, field + "::text=ANY(%s) AND " + extra, [list(values)])

    def children(self, table, fk, parent, extra="TRUE"):
        self.matching(table, fk, self.rows[parent], extra)

    def parents(self, table, parent, fk):
        self.matching(parent, "id", self.values(table, fk))

    def follow(self, fallback):
        visited = set()
        while True:
            needed = defaultdict(set)
            for table, rows in list(self.rows.items()):
                for key, row in rows.items():
                    if (table, key) in visited:
                        continue
                    visited.add((table, key))
                    for field, other, required in self.refs[table]:
                        value = row[field]
                        if value is None or value in self.rows[other]:
                            continue
                        if other in MASTER or other.startswith("reference_"):
                            needed[other].add(value)
                        elif other == "employee" and required:
                            row[field] = fallback
                        elif not required:
                            row[field] = None
                        else:
                            raise CommandError(f"缺少必要关联 {table}.{field} → {other}")
            if not needed:
                return
            for table, ids in needed.items():
                self.matching(table, "id", ids)
                if not ids <= self.rows[table].keys():
                    raise CommandError(f"{table} 的基础资料不完整。")

    def store(self, target):
        # These triggers model placing a new order. Restore the already scheduled snapshot as a unit.
        schedule_tables = ("production_schedule", "production_schedule_product", "production_schedule_product_craft")
        for table in schedule_tables:
            target.execute(sql.SQL("ALTER TABLE {} DISABLE TRIGGER USER").format(sql.Identifier(table)))
        target.execute("SET CONSTRAINTS ALL DEFERRED")
        for table, rows in self.rows.items():
            if not rows:
                continue
            cols = self.cols[table]
            statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
                sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, cols)))
            with target.cursor().copy(statement) as copy:
                for row in rows.values():
                    copy.write_row([row[k] for k in cols])
            sequence = target.execute("SELECT pg_get_serial_sequence(%s,'id')", [table]).fetchone()[0]
            if sequence:
                target.execute("SELECT setval(%s::regclass,%s,true)", [sequence, max(map(int, rows))])
        target.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for table in schedule_tables:
            target.execute(sql.SQL("ALTER TABLE {} ENABLE TRIGGER USER").format(sql.Identifier(table)))


def order_rows(data):
    data.add("production_task", "task_number='HT26170' AND archived_at IS NULL")
    data.children("production_task_product", "production_task_id", "production_task")
    data.children("production_schedule", "production_task_id", "production_task", "record_status='ACTIVE'")
    data.children("production_schedule_product", "schedule_id", "production_schedule", "removed_at IS NULL")
    data.children("production_schedule_product_craft", "schedule_product_id", "production_schedule_product",
                  "craft_type_snapshot='INTERNAL' AND removed_at IS NULL")
    if len(data.rows["production_schedule_product"]) != 1 or len(data.rows["production_task_product"]) != 1:
        raise CommandError("本机训练需要 HT26170 的唯一排产产品。")
    data.parents("production_schedule_product_craft", "workshop_config_craft", "craft_id")
    product = next(iter(data.rows["production_task_product"].values()))
    data.add("workshop_config_operation", "craft_id::text=ANY(%s) AND status='ACTIVE' AND product_name=ANY(%s)",
             [list(data.rows["workshop_config_craft"]), ["", product["product_name_snapshot"]]])
    # The shared sewn-stock identity uses this craft even for a wholly internal plan.
    data.add("workshop_config_craft", "status='ACTIVE' AND craft_type='EXTERNAL' AND outsourcing_code='SEWING'")
    data.add("bom", "id=(SELECT id FROM bom WHERE product_line_id=%s AND archived_at IS NULL "
             "ORDER BY version_number DESC LIMIT 1) AND status='VERIFIED'", [product["id"]])
    if not data.rows["bom"]:
        raise CommandError("当前 BOM 尚未确认。")
    data.children("bom_section", "bom_id", "bom")
    data.children("bom_line", "section_id", "bom_section")
    data.parents("bom_line", "material_catalog", "material_catalog_id")
    data.children("material_catalog_allowed_unit", "catalog_id", "material_catalog", "archived_at IS NULL")
    data.children("material_catalog_attribute_value", "catalog_id", "material_catalog", "archived_at IS NULL")
    data.children("material_issue_order_requirement", "production_task_id", "production_task")
    data.add("material_issue_requirement_contribution", "is_current AND requirement_id::text=ANY(%s) AND bom_id::text=ANY(%s)",
             [list(data.rows["material_issue_order_requirement"]), list(data.rows["bom"])])
    for row in data.rows["material_issue_order_requirement"].values():
        row.update(internal_issued_quantity="0", outsourcing_issued_quantity="0")
    data.children("inventory_public_stock_balance", "material_catalog_id", "material_catalog")
    data.children("inventory_public_stock_movement", "product_line_id", "production_task_product")
    if data.values("inventory_public_stock_movement", "source_type") != {"MATERIAL_INBOUND"}:
        raise CommandError("该任务的仓库记录类型已变更，需核对来源单据。")
    data.parents("inventory_public_stock_movement", "inventory_material_inbound", "source_id")
    data.parents("inventory_public_stock_movement", "inventory_material_inbound_line", "source_line_id")
    data.add("inventory_public_stock_cutover_control")
    data.add("inventory_warehouse", "status='ACTIVE' AND warehouse_type IN ('SEMI_FINISHED','FINISHED')")
    data.children("inventory_warehouse_zone", "warehouse_id", "inventory_warehouse", "status='ACTIVE'")
    data.add("inventory_warehouse_location", "id IN (SELECT DISTINCT ON (zone_id) id FROM inventory_warehouse_location "
             "WHERE status='ACTIVE' AND zone_id::text=ANY(%s) ORDER BY zone_id,location_number)", [list(data.rows["inventory_warehouse_zone"])])
    for table in ("reference_number_rule", "django_migrations"):
        data.add(table)


def training_people(data, members):
    data.matching("employee", "id", members, "status='ACTIVE'")
    data.parents("employee", "auth_user", "user_id")
    data.children("employee_role_assignment", "employee_id", "employee", "effective_to IS NULL")
    data.children("employee_organization_assignment", "employee_id", "employee", "effective_to IS NULL")
    data.children("workshop_reporting_scope", "employee_id", "employee", "is_active")
    data.parents("employee_role_assignment", "role_profile", "role_profile_id")
    data.add("role_profile", "archived_at IS NULL AND (role_code=ANY(%s) OR display_name=ANY(%s))",
             [["FACTORY_MANAGER", "WAREHOUSE_KEEPER"], [name for name, _ in WORKERS.values()]])
    data.children("role_action_grant", "role_id", "role_profile")
    data.children("role_grant_resource", "grant_id", "role_action_grant")
    data.children("role_grant_material_section", "grant_id", "role_action_grant")
    groups = data.values("role_profile", "auth_group_id")
    data.matching("auth_group_permissions", "group_id", groups)
    data.add("auth_user_groups", "user_id::text=ANY(%s) AND group_id::text=ANY(%s)",
             [list(data.rows["auth_user"]), list(groups)])
    data.children("auth_user_user_permissions", "user_id", "auth_user")
    people = data.rows["employee"]
    accounts = data.rows["auth_user"]
    for pk, member in members.items():
        person = people[pk]
        code = f"TRAIN-{member['training']['workshop']}-DIRECTOR"
        if person["user_id"] != str(member["user"]):
            raise CommandError("主管账号已变化，请重新准备训练资料。")
        person.update(employee_code=code, email="", phone="", hired_at=None, left_at=None)
        accounts[person["user_id"]].update(username=code.lower(), last_login=None, password="!", first_name="",
                                          last_name="", email="", is_staff="false", is_superuser="false")
    role_map = {r["role_code"]: r for r in data.rows["role_profile"].values()}
    worker_roles = {r["display_name"]: r for r in role_map.values()}
    roles = data.rows["employee_role_assignment"]
    depts = data.rows["employee_organization_assignment"]
    dept_template = next(row for row in depts.values() if row["is_primary"] == "true")
    role_template = next(iter(roles.values()))
    template = next(iter(people.values()))
    for workshop, director in [(m["training"]["workshop"], people[pk]) for pk, m in members.items()] + [(None, template)]:
        if workshop:
            role_name, position = WORKERS[workshop]
            assignments = [(f"TRAIN-{workshop}-{suffix}", f"{position}练习员工{label}", worker_roles[role_name])
                           for suffix, label in (("A", "甲"), ("B", "乙"))]
            assignments += [(f"TRAIN-{workshop}-{suffix}", f"{position}报工员工{label}", worker_roles[role_name])
                            for suffix, label in (("C", "丙"), ("D", "丁"))]
        else:
            assignments = [("TRAIN-APPROVER", "练习厂长", role_map["FACTORY_MANAGER"]),
                           ("TRAIN-WAREHOUSE", "练习仓管", role_map["WAREHOUSE_KEEPER"])]
        for code, name, role in assignments:
            uid = str(max(map(int, accounts)) + 1)
            pid = str(uuid4())
            accounts[uid] = dict(accounts[director["user_id"]], id=uid, username=code.lower())
            people[pid] = dict(director, id=pid, user_id=uid, employee_code=code, display_name=name,
                               workshop_id=director["workshop_id"] if workshop else None,
                               workshop_is_supervisor="false", workshop_position=position if workshop else "")
            rid, did = str(uuid4()), str(uuid4())
            roles[rid] = dict(role_template, id=rid, employee_id=pid, role_profile_id=role["id"], assigned_by_employee_id=None)
            depts[did] = dict(dept_template, id=did, employee_id=pid, position_title=name,
                              organization_unit_id=role["department_id"], assigned_by_employee_id=None)
            links = data.rows["auth_user_groups"]
            lid = str(max(map(int, links), default=0) + 1)
            links[lid] = dict(id=lid, user_id=uid, group_id=role["auth_group_id"])
    return next(person["id"] for person in people.values() if person["employee_code"] == "TRAIN-WAREHOUSE")


def scrub(data):
    for row in data.rows["product_catalog"].values():
        row.update(source_filename="", source_sha256="", source_sheet="", source_row=None, source_raw_fields="{}")
    for row in data.rows["production_task"].values():
        row.update(contract_number="", special_requirements_html="", packaging_method_html="")
    for row in data.rows["production_task_product"].values():
        row.update(unit_price="0", total_amount="0", special_requirements="", packaging_method="",
                   customer_color_snapshot="", customer_product_name_snapshot="", customer_specification_snapshot="")
    for row in data.rows["production_schedule"].values():
        snapshot = json.loads(row["source_snapshot"])
        row["source_snapshot"] = json.dumps({k: snapshot[k] for k in
            ("task_number", "order_date", "delivery_date", "planned_start_date", "planned_end_date")})
    for row in data.rows["bom"].values():
        row.update(source_metadata="{}", source_original_name="")
    for row in data.rows["bom_line"].values():
        # raw_values contains the maintained cutting/yield/pipe math used by the real issue APIs.
        row.update(source_formulas="{}")
    for row in data.rows["inventory_warehouse"].values():
        row.update(address="", contact_phone="", responsible_person_name="")
    for row in data.rows["inventory_material_inbound"].values():
        row.update(remark="", manual_request_snapshot="{}")
    for row in data.rows["inventory_material_inbound_line"].values():
        row.update(supplier_name_snapshot="", supplier_number_snapshot="", sales_order_number_snapshot="",
                   purchase_order_number_snapshot="", remark="", quality_remark="")
    for row in data.rows["inventory_public_stock_movement"].values():
        snapshot = json.loads(row["snapshot"])
        snapshot.pop("purchase_order_number", None)
        row["snapshot"] = json.dumps(snapshot, ensure_ascii=False)


def align_stock_identities(target):
    """Keep the physical stock and ledger IDs, and index each historic saved selection with today's algorithm."""
    from apps.inventory.catalog_stock_identity import build_catalog_stock_identity
    from .training_database import owns_name
    name, tag = target.execute("SELECT datname,shobj_description(oid,'pg_database') FROM pg_database "
                               "WHERE datname=current_database()").fetchone()
    if not owns_name(name, tag):
        raise CommandError("仅能重建本次课程专库内的物料匹配索引。")
    balances = target.execute("SELECT id,stock_kind,identity_key,identity_snapshot,material_catalog_id,raw_bar_length_m,"
                              "unit_id,zone_id,quality FROM inventory_public_stock_balance WHERE stock_kind='CATALOG_RAW' "
                              "FOR UPDATE").fetchall()
    groups = defaultdict(list)
    for pk, kind, key, snapshot, catalog, length, unit, zone, quality in balances:
        current = build_catalog_stock_identity(material_catalog_id=catalog,
            material_selection_snapshot=snapshot["material_selection_snapshot"], raw_bar_length_m=length)
        if (current["unit_id"] != str(unit) or current["stock_kind"] != kind or current["raw_bar_length_m"] != length
                or current["identity_snapshot"]["material_selection_snapshot"] != snapshot["material_selection_snapshot"]):
            raise CommandError("训练余额的选料、单位或管长不一致。")
        identity = (kind, current["identity_key"], unit, zone, quality)
        groups[identity].append((pk, key, current))
    updates = []
    for group in groups.values():
        # Ambiguous historic encodings are kept intact. Never select or merge a stock batch by guesswork.
        if len(group) == 1:
            pk, key, current = group[0]
            if current["identity_key"] != key:
                updates.append((current["identity_key"], Jsonb(current["identity_snapshot"]), pk))
    with target.cursor() as cursor:
        cursor.executemany("UPDATE inventory_public_stock_balance SET identity_key=%s,identity_snapshot=%s WHERE id=%s",
                           updates)
    return len(updates)


def populate(target, campaign):
    with closing(private_connection(settings.DATABASES["default"]["NAME"])) as source, source.transaction():
        source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = OrderRows(source)
        order_rows(data)
        fallback = training_people(data, campaign["members"])
        data.follow(fallback)
        scrub(data)
        data.store(target)
        align_stock_identities(target)
        target.execute("CREATE TABLE hq_training_course_completion (course_id varchar(48) PRIMARY KEY, "
                       "completed_at timestamptz NOT NULL DEFAULT current_timestamp)")
