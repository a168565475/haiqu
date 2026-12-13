"""名单导入（M5-T1/T2）：上传 Excel / CSV → 认列 → 预览（新增 / 重复 / 疑似重复 / 问题行）→ 确认导入。

判重：官网域名相同 = 同一家（自动并入已有公司）；没官网时公司名（去掉 GmbH / Ltd 等后缀）+ 国家相同 = 疑似重复，
由人选「并入 / 当新的 / 跳过」。同一个文件里同一家的多行（多个联系人）合成一家。联系人在同一家公司里按邮箱判重。
"""
import csv
import io
import re
import unicodedata
from datetime import date, datetime

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.mailer import queue as send_queue

from . import visibility
from .countries import country_code
from .models import ChannelKind, CompanyType, ImportBatch, ImportStatus, LeadCompany, LeadContact
from .normalization import normalize_domain, normalize_email

MAX_ROWS = 2000
MAX_BYTES = 5 * 1024 * 1024
TEMPLATE_HEADERS = ["公司名", "官网", "国家", "联系人", "职位", "邮箱", "电话", "备注"]

# 字段 → (中文名, 表头可能的写法)。表头比较时去掉空格和标点、转小写。
FIELDS = {
    "company_name": ("公司名", ["公司名", "公司名称", "公司", "企业名称", "客户名称", "company", "companyname", "organization",
                              "organisation", "organizationname", "account", "accountname", "business", "firma", "empresa",
                              "azienda", "societe", "société"]),
    "website": ("官网", ["官网", "网站", "网址", "公司网站", "域名", "website", "web", "url", "site", "homepage", "domain",
                        "companywebsite", "companydomain", "webseite", "sitioweb", "sitoweb"]),
    "country": ("国家", ["国家", "国家地区", "国家/地区", "地区", "country", "countryregion", "nation", "land", "pais", "país",
                        "paese", "pays", "companycountry", "hqcountry"]),
    "contact_name": ("联系人", ["联系人", "联系人姓名", "姓名", "名字", "contact", "contactname", "name", "fullname",
                              "contactperson", "person", "ansprechpartner", "contatto", "contacto", "采购产品经理姓名",
                              "采购经理姓名", "采购姓名", "产品经理姓名", "推荐联系人姓名", "推荐联系人", "关键联系人",
                              "buyername", "buyer", "purchasingmanager"]),
    "first_name": ("名", ["名", "firstname", "givenname", "first", "vorname", "nombre"]),
    "last_name": ("姓", ["姓", "lastname", "surname", "familyname", "last", "nachname", "apellido", "cognome"]),
    "title": ("职位", ["职位", "职务", "头衔", "title", "jobtitle", "position", "role", "designation", "funktion", "cargo",
                      "ruolo"]),
    "email": ("邮箱", ["邮箱", "电子邮箱", "邮件", "邮箱地址", "email", "e-mail", "emailaddress", "mail", "workemail",
                      "businessemail", "contactemail", "correo", "posta", "公开邮箱商务入口", "公开邮箱", "商务邮箱",
                      "联系邮箱", "公司邮箱"]),
    "phone": ("电话", ["电话", "手机", "联系电话", "phone", "telephone", "tel", "mobile", "phonenumber", "telefon", "telefono",
                      "teléfono", "公开电话", "公司电话"]),
    "company_type": ("公司类型", ["公司类型", "客户类型", "企业类型", "类型", "companytype", "customertype", "businesstype",
                                 "type"]),
    "brand": ("品牌", ["品牌", "品牌名", "品牌名称", "主要品牌", "brand", "brands", "brandname", "marke", "marca", "marchio"]),
    "products": ("主营产品", ["主营产品", "主要产品", "经营产品", "产品", "产品品类", "主营品类", "products", "product",
                              "mainproducts", "productcategories", "categories", "produkte", "productos", "prodotti"]),
    "notes": ("备注", ["备注", "说明", "notes", "note", "remark", "remarks", "comment", "comments", "description"]),
}
DECISIONS = {"MERGE", "NEW", "SKIP"}
# 公司类型：表格里的写法 → CompanyType（按顺序找关键词，先命中的算）。
TYPE_WORDS = [
    ("ECOMMERCE", ["电商", "亚马逊", "amazon", "ecommerce", "e-commerce", "online", "网店", "独立站", "dtc"]),
    ("IMPORTER", ["进口", "importer", "import"]),
    ("DISTRIBUTOR", ["分销", "批发", "经销", "代理", "distributor", "wholesale", "dealer"]),
    ("RETAILER", ["零售", "商超", "超市", "连锁", "百货", "retail", "store", "supermarket"]),
    ("BRAND", ["品牌", "brand"]),
    ("MANUFACTURER", ["制造", "工厂", "生产", "manufacturer", "factory"]),
]
LEGAL_SUFFIXES = {
    "gmbh", "mbh", "co", "kg", "ag", "ug", "ohg", "ltd", "limited", "llc", "inc", "incorporated", "corp", "corporation",
    "company", "srl", "spa", "sa", "sas", "sarl", "sl", "slu", "bv", "nv", "ab", "oy", "oyj", "as", "asa", "aps", "plc",
    "pty", "pte", "lp", "llp", "se", "kft", "sro", "spzoo", "sp", "zoo", "doo", "ehf", "group", "holding", "holdings",
    "the", "and", "und", "et", "y", "e",
}


# ── 读文件 ──

def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (datetime, date)):
        value = value.isoformat()
    return unicodedata.normalize("NFKC", str(value)).strip()[:1000]


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _read_rows(file_name: str, data: bytes) -> list[list[str]]:
    name = file_name.lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 - 坏文件统一提示
            raise ValidationError({"file": ["读不了这个 Excel 文件，请另存为 .xlsx 再试。"]}) from None
        sheet = workbook.worksheets[0]
        rows = []
        for values in sheet.iter_rows(values_only=True):
            rows.append([_cell(value) for value in values])
            if len(rows) > MAX_ROWS + 50:
                break
        workbook.close()
        return rows
    if name.endswith((".csv", ".txt")):
        text = _decode(data)
        try:
            dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return [[_cell(value) for value in row] for row in csv.reader(io.StringIO(text), dialect)]
    if name.endswith(".xls"):
        raise ValidationError({"file": ["不支持旧的 .xls 格式，请在 Excel 里另存为 .xlsx。"]})
    raise ValidationError({"file": ["只支持 .xlsx 或 .csv 文件。"]})


def parse_file(file_name: str, data: bytes) -> tuple[list[str], list[list[str]]]:
    if len(data) > MAX_BYTES:
        raise ValidationError({"file": ["文件不能超过 5 MB。"]})
    rows = [row for row in _read_rows(file_name, data) if any(row)]
    header_at = next((index for index, row in enumerate(rows) if sum(1 for cell in row if cell) >= 2), None)
    if header_at is None:
        raise ValidationError({"file": ["表格里没有内容，第一行应该是表头（公司名、官网、国家、邮箱…）。"]})
    headers = rows[header_at]
    body = rows[header_at + 1:]
    if not body:
        raise ValidationError({"file": ["表格只有表头，没有数据行。"]})
    if len(body) > MAX_ROWS:
        raise ValidationError({"file": [f"一次最多导入 {MAX_ROWS} 行，这个文件有 {len(body)} 行，请分开导入。"]})
    width = max(len(headers), *(len(row) for row in body))
    headers = [headers[i] if i < len(headers) and headers[i] else f"第 {i + 1} 列" for i in range(width)]
    body = [row + [""] * (width - len(row)) for row in body]
    return headers, body


def _key(header: str) -> str:
    return re.sub(r"[\s_\-./:：（）()]+", "", unicodedata.normalize("NFKC", header).lower())


def guess_mapping(headers: list[str]) -> dict[str, int]:
    keys = [_key(header) for header in headers]
    mapping: dict[str, int] = {}
    used: set[int] = set()
    for exact in (True, False):
        for field, (_, names) in FIELDS.items():
            if field in mapping:
                continue
            wanted = {_key(name) for name in names}
            for index, key in enumerate(keys):
                if index in used or not key:
                    continue
                if (key in wanted) if exact else any(len(name) >= 4 and name in key for name in wanted):
                    mapping[field] = index
                    used.add(index)
                    break
    if "contact_name" in mapping and ("first_name" in mapping or "last_name" in mapping):
        # 「Name」既可能是公司名也可能是人名；有名和姓两列时，单独的「Name」不当联系人
        if _key(headers[mapping["contact_name"]]) == "name":
            mapping.pop("contact_name")
    return mapping


def clean_mapping(mapping: dict, width: int) -> dict[str, int]:
    cleaned = {}
    for field, index in (mapping or {}).items():
        if field not in FIELDS or index in (None, ""):
            continue
        try:
            index = int(index)
        except (TypeError, ValueError):
            raise ValidationError({"mapping": [f"「{FIELDS[field][0]}」对应的列不对。"]}) from None
        if not 0 <= index < width:
            raise ValidationError({"mapping": [f"「{FIELDS[field][0]}」对应的列不存在。"]})
        if index in cleaned.values():
            raise ValidationError({"mapping": ["同一列不能对应两个字段。"]})
        cleaned[field] = index
    return cleaned


def company_type_code(raw: str) -> str:
    text = (raw or "").strip().casefold()
    if not text:
        return ""
    for code, words in TYPE_WORDS:
        if any(word in text for word in words):
            return code
    return "OTHER"


def split_products(raw: str) -> list[str]:
    parts = [part.strip(" .。") for part in re.split(r"[,，;；、/|\n]+", raw or "")]
    return list(dict.fromkeys(part[:80] for part in parts if part))[:20]


# ── 判重 ──

def loose_name(name: str) -> str:
    """宽松公司名：去掉法律后缀和标点，只用来找「疑似重复」，不自动合并。"""
    text = unicodedata.normalize("NFKC", name or "").lower()
    text = re.sub(r"s\.?\s?r\.?\s?l\.?|s\.?\s?p\.?\s?a\.?|s\.?\s?a\.?\s?s\.?|sp\.?\s?z\s?o\.?\s?o\.?|a/s|&", " ", text)
    tokens = [token for token in re.split(r"[^\w]+", text) if token]
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    while len(tokens) > 1 and tokens[0] in {"the"}:
        tokens.pop(0)
    return "".join(tokens)


def _value(row: list[str], mapping: dict, field: str) -> str:
    index = mapping.get(field)
    return row[index].strip() if index is not None and index < len(row) else ""


def _existing_index():
    by_domain, by_loose = {}, {}
    for company in LeadCompany.objects.filter(archived_at__isnull=True).only("id", "name", "website_domain", "country_code",
                                                                             "owner_employee_id"):
        if company.website_domain:
            by_domain[company.website_domain] = company
        by_loose.setdefault((loose_name(company.name), company.country_code), []).append(company)
    return by_domain, by_loose


def analyze(batch: ImportBatch) -> dict:
    mapping = batch.mapping
    if "company_name" not in mapping:
        return {"ready": False, "missing": ["company_name"], "rows": [], "groups": [], "counts": {}}
    by_domain, by_loose = _existing_index()
    # 上传人看不到全部公司时，别人负责的公司不能并入、也不显示名字：整组跳过
    uploader = batch.uploaded_by_employee
    restricted = not (uploader and uploader.user_id and uploader.user.has_perm(visibility.SEE_ALL))
    rows_out, groups, group_at = [], [], {}
    for index, row in enumerate(batch.rows):
        name = _value(row, mapping, "company_name")
        website = _value(row, mapping, "website")
        country_raw = _value(row, mapping, "country")
        email_raw = _value(row, mapping, "email")
        contact = _value(row, mapping, "contact_name") or " ".join(
            part for part in (_value(row, mapping, "first_name"), _value(row, mapping, "last_name")) if part)
        problems, warnings = [], []
        domain = normalize_domain(website) if website else ""
        if website and not domain:
            warnings.append("官网认不出，导入时留空")
        country = country_code(country_raw)
        if country_raw and not country:
            warnings.append(f"国家认不出：{country_raw}")
        email = normalize_email(email_raw) if email_raw else ""
        if email_raw and not email:
            warnings.append("邮箱格式不对，不导入这个邮箱")
        if email and send_queue.is_suppressed(email):
            warnings.append("邮箱在禁止发送名单里，导入后也不会发信")
        if not name:
            problems.append("没有公司名")
        item = {"index": index, "company_name": name, "website": website, "domain": domain, "country_code": country,
                "contact_name": contact[:150], "title": _value(row, mapping, "title")[:150], "email": email,
                "phone": _value(row, mapping, "phone")[:80], "notes": _value(row, mapping, "notes"),
                "company_type": company_type_code(_value(row, mapping, "company_type")),
                "brand": _value(row, mapping, "brand")[:150], "products": split_products(_value(row, mapping, "products")),
                "problems": problems, "warnings": warnings, "group": None}
        rows_out.append(item)
        if problems:
            continue
        key = f"d:{domain}" if domain else f"n:{loose_name(name)}|{country}"
        if key not in group_at:
            group_at[key] = len(groups)
            groups.append({"index": len(groups), "key": key, "company_name": name, "domain": domain, "country_code": country,
                           "row_indexes": [], "match_kind": "NEW", "match_company_id": None, "match_company_name": ""})
        group = groups[group_at[key]]
        group["row_indexes"].append(index)
        group["country_code"] = group["country_code"] or country
        item["group"] = group["index"]

    counts = {"rows": len(rows_out), "problem_rows": sum(1 for row in rows_out if row["problems"]),
              "warning_rows": sum(1 for row in rows_out if row["warnings"] and not row["problems"]),
              "new": 0, "existing": 0, "suspect": 0, "undecided": 0, "skipped": 0, "contacts_new": 0, "contacts_existing": 0}
    for group in groups:
        existing = by_domain.get(group["domain"]) if group["domain"] else None
        candidates = []
        if existing:
            group.update(match_kind="DOMAIN", match_company_id=str(existing.pk), match_company_name=existing.name)
        else:
            # 同名同国但域名不同也算疑似（可能换过官网或有多个国家站），让人选。
            candidates = by_loose.get((loose_name(group["company_name"]), group["country_code"]), [])
            if candidates:
                group.update(match_kind="SUSPECT", match_company_id=str(candidates[0].pk),
                             match_company_name=candidates[0].name)
        match_owner = None
        if group["match_kind"] != "NEW":
            matched = existing or candidates[0]
            match_owner = matched.owner_employee_id
        if restricted and group["match_kind"] != "NEW" and match_owner != getattr(uploader, "pk", None):
            group.update(match_kind="TAKEN", match_company_id=None, match_company_name="")
        decision = batch.decisions.get(str(group["index"]), "")
        if group["match_kind"] == "TAKEN":
            decision = "SKIP"
        if decision == "MERGE" and group["match_kind"] != "SUSPECT":
            decision = ""
        group["decision"] = decision
        _count_contacts(group, rows_out, counts)
        if group["match_kind"] == "SUSPECT":
            counts["suspect"] += 1  # 疑似重复总数（不管选了什么）
        if decision == "SKIP":
            counts["skipped"] += 1
        elif group["match_kind"] == "DOMAIN" or decision == "MERGE":
            counts["existing"] += 1
        elif group["match_kind"] == "SUSPECT" and not decision:
            counts["undecided"] += 1
        else:
            counts["new"] += 1
    return {"ready": counts["undecided"] == 0 and bool(groups), "missing": [], "rows": rows_out, "groups": groups,
            "counts": counts}


def _count_contacts(group, rows_out, counts):
    existing_emails = set()
    if group["match_company_id"] and (group["match_kind"] == "DOMAIN" or group["decision"] == "MERGE"):
        existing_emails = set(LeadContact.objects.filter(company_id=group["match_company_id"], archived_at__isnull=True)
                              .exclude(email_normalized="").values_list("email_normalized", flat=True))
    seen, new, old = set(), 0, 0
    for index in group["row_indexes"]:
        row = rows_out[index]
        if not (row["email"] or row["contact_name"]):
            continue
        if row["email"] and (row["email"] in existing_emails or row["email"] in seen):
            old += 1
            continue
        seen.add(row["email"])
        new += 1
    group["contacts_new"], group["contacts_existing"] = new, old
    if group["decision"] != "SKIP":
        counts["contacts_new"] += new
        counts["contacts_existing"] += old


# ── 写操作 ──

@transaction.atomic
def create_batch(*, file_name: str, data: bytes, actor_employee, owner_employee) -> ImportBatch:
    headers, rows = parse_file(file_name, data)
    batch = ImportBatch(file_name=file_name[:255], uploaded_by_employee=actor_employee,
                        owner_employee=owner_employee or actor_employee, headers=headers, rows=rows,
                        mapping=guess_mapping(headers))
    batch.analysis = analyze(batch)
    batch.save()
    return batch


def _locked_preview(batch: ImportBatch) -> ImportBatch:
    batch = ImportBatch.objects.select_for_update().get(pk=batch.pk)
    if batch.status != ImportStatus.PREVIEW:
        raise ValidationError({"detail": [f"这次导入已经{batch.get_status_display()}，不能再改。"]})
    return batch


_UNSET = object()


@transaction.atomic
def update_batch(*, batch: ImportBatch, mapping=None, decisions=None, owner_employee=None, source_channel=_UNSET) -> ImportBatch:
    batch = _locked_preview(batch)
    if source_channel is not _UNSET:
        if source_channel is not None and (source_channel.kind != ChannelKind.IMPORT or not source_channel.is_enabled):
            raise ValidationError({"source_channel_id": ["只能选已启用的「导入名单」渠道。"]})
        batch.source_channel = source_channel
    if mapping is not None:
        batch.mapping = clean_mapping(mapping, len(batch.headers))
        batch.decisions = {}
    if decisions is not None:
        for key, value in decisions.items():
            if value not in DECISIONS | {""}:
                raise ValidationError({"decisions": ["只能选「并入已有」「当新公司」「跳过」。"]})
            if value:
                batch.decisions[str(key)] = value
            else:
                batch.decisions.pop(str(key), None)
    if owner_employee is not None:
        batch.owner_employee = owner_employee
    batch.analysis = analyze(batch)
    batch.save()
    return batch


@transaction.atomic
def cancel_batch(*, batch: ImportBatch) -> ImportBatch:
    batch = _locked_preview(batch)
    batch.status = ImportStatus.CANCELLED
    batch.rows = []  # 取消后不再保留名单内容
    batch.save(update_fields=["status", "rows", "updated_at"])
    return batch


def _group_details(group, rows_out) -> dict:
    rows = [rows_out[i] for i in group["row_indexes"]]
    brands = list(dict.fromkeys(row["brand"] for row in rows if row.get("brand")))
    return {
        "company_type": next((row["company_type"] for row in rows if row.get("company_type")), ""),
        "products": list(dict.fromkeys(p for row in rows for p in row.get("products", [])))[:20],
        "brand_note": f"品牌：{'、'.join(brands)}" if brands else "",
    }


def _company_for(group, batch, rows_out, result) -> LeadCompany:
    details = _group_details(group, rows_out)
    if group["match_kind"] == "DOMAIN" or group["decision"] == "MERGE":
        company = LeadCompany.objects.select_for_update().get(pk=group["match_company_id"])
        changed = []
        if not company.website_domain and group["domain"]:
            company.website_url = next(rows_out[i]["website"] for i in group["row_indexes"] if rows_out[i]["domain"])
            changed.append("website_url")
        if not company.country_code and group["country_code"]:
            company.country_code = group["country_code"]
            changed.append("country_code")
        if company.company_type == CompanyType.UNKNOWN and details["company_type"]:
            company.company_type = details["company_type"]
            changed.append("company_type")
        if not company.product_categories and details["products"]:
            company.product_categories = details["products"]
            changed.append("product_categories")
        if changed:
            company.save()
        result["companies_merged"] += 1
        return company
    notes = "\n".join(note for note in dict.fromkeys(
        [details["brand_note"], *(rows_out[i]["notes"] for i in group["row_indexes"])]) if note)
    website = next((rows_out[i]["website"] for i in group["row_indexes"] if rows_out[i]["domain"]), "")
    try:
        with transaction.atomic():
            company = LeadCompany.objects.create(
                name=group["company_name"][:250], website_url=website[:500], country_code=group["country_code"],
                owner_employee=batch.owner_employee, source_system="import", external_id=f"{batch.pk}:{group['index']}",
                import_batch=batch, notes=f"导入自 {batch.file_name}" + (f"\n{notes}" if notes else ""),
                company_type=details["company_type"] or CompanyType.UNKNOWN, product_categories=details["products"],
                source_channel=batch.source_channel,
            )
    except IntegrityError:
        # 预览之后有人用同一个官网新建了公司：并入那家
        company = LeadCompany.objects.select_for_update().get(website_domain=group["domain"], archived_at__isnull=True)
        result["companies_merged"] += 1
        return company
    result["companies_created"] += 1
    result["created_ids"].append(str(company.pk))
    return company


@transaction.atomic
def confirm_batch(*, batch: ImportBatch) -> ImportBatch:
    batch = _locked_preview(batch)
    analysis = analyze(batch)
    if not analysis["groups"]:
        raise ValidationError({"detail": ["没有能导入的公司（检查一下「公司名」对应的列）。"]})
    if analysis["counts"]["undecided"]:
        raise ValidationError({"detail": [f"还有 {analysis['counts']['undecided']} 家疑似重复没选怎么处理。"]})
    rows_out = analysis["rows"]
    result = {"companies_created": 0, "companies_merged": 0, "contacts_created": 0, "contacts_skipped": 0,
              "companies_skipped": 0, "problem_rows": analysis["counts"]["problem_rows"], "created_ids": []}
    touched: set[str] = set()
    for group in analysis["groups"]:
        if group["decision"] == "SKIP":
            result["companies_skipped"] += 1
            continue
        company = _company_for(group, batch, rows_out, result)
        existing = {contact.email_normalized: contact for contact in company.contacts.filter(archived_at__isnull=True)}
        names = {contact.full_name.casefold() for contact in existing.values() if contact.full_name}
        for index in group["row_indexes"]:
            row = rows_out[index]
            if not (row["email"] or row["contact_name"]):
                continue
            if (row["email"] and row["email"] in existing) or (not row["email"] and row["contact_name"].casefold() in names):
                result["contacts_skipped"] += 1
                continue
            contact = LeadContact.objects.create(
                company=company, full_name=row["contact_name"], title=row["title"], email=row["email"], phone=row["phone"],
                source_system="import", external_id=f"{batch.pk}:{index}",
            )
            existing[contact.email_normalized or f"name:{index}"] = contact
            names.add(contact.full_name.casefold())
            result["contacts_created"] += 1
            touched.add(str(company.pk))
    batch.status, batch.imported_at = ImportStatus.IMPORTED, timezone.now()
    batch.analysis, batch.result = analysis, result
    batch.save()
    from . import verification  # 导入后自动排队核验（M5-T4）

    verification.request_verification(company_ids=set(result["created_ids"]) | touched)
    return batch


def template_bytes() -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "名单"
    sheet.append(TEMPLATE_HEADERS)
    sheet.append(["Example Garden GmbH", "https://example-garden.de", "Germany", "Anna Example", "Head of Purchasing",
                  "anna@example-garden.de", "+49 30 000000", "展会认识"])
    for column, width in zip("ABCDEFGH", (28, 30, 12, 18, 20, 30, 18, 20)):
        sheet.column_dimensions[column].width = width
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
