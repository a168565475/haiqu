"""读取本地应付工作簿的目录和逐家明细。"""
import json
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from django.conf import settings
from rest_framework.exceptions import APIException, NotFound

from apps.outsourcing.models import OutsourcingFactory
from apps.procurement.models import Supplier, SupplierType


EVENT_FIELDS = {"goods": ("goods", "business_date"), "invoice": ("invoiced", "invoice_date"),
                "payment": ("paid", "payment_date")}
SEARCH_FIELDS = ("source_row", "document_number", "task_number", "item", "specification", "color", "invoice_number")


class DirectoryUnavailable(APIException):
    status_code = 503
    api_error_code = "LEDGER_DIRECTORY_UNAVAILABLE"
    default_detail = "本地往来目录数据不完整，请重新生成目录后再试。"


def read_directory(code=None):
    path = settings.BASE_DIR / "var" / "finance_directory" / "ledger-directory.zip"
    try:
        # 原子换版时保证目录和明细来自同一个打开的快照。
        with ZipFile(path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            if (manifest["schema_version"] != 1 or not isinstance(manifest["rows"], list)
                    or not {"source_name", "source_sha256", "reserved_codes", "totals"} <= manifest.keys()):
                raise DirectoryUnavailable()
            if code is None:
                return manifest
            party = next((r for r in manifest["rows"] if r["code"] == code), None)
            if party is None:
                raise NotFound("该 A 编号没有往来明细表。")
            rows = json.loads(archive.read(f"{code}.json"))
            if not isinstance(rows, list) or len(rows) != party["row_count"]:
                raise DirectoryUnavailable()
            return party, rows
    except FileNotFoundError as exc:
        raise DirectoryUnavailable("尚未配置本地往来目录数据。") from exc
    except (OSError, BadZipFile, CompressionError, KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise DirectoryUnavailable() from exc


def directory_parties():
    manifest = read_directory()
    rows = sorted(manifest["rows"], key=lambda r: r["code"])
    def numbers(kind):
        return [r["party_number"] for r in rows if r["party_type"] == kind]

    suppliers = Supplier.objects.filter(supplier_type=SupplierType.MATERIAL, supplier_number__in=numbers("SUPPLIER"))
    factories = OutsourcingFactory.objects.filter(factory_number__in=numbers("FACTORY"))
    by_type = {"SUPPLIER": dict(suppliers.values_list("supplier_number", "pk")),
               "FACTORY": dict(factories.values_list("factory_number", "pk"))}
    meta = {key: manifest[key] for key in ("schema_version", "source_name", "source_sha256", "reserved_codes", "totals")}
    return {
        "data": [{**r, "party_id": by_type.get(r["party_type"], {}).get(r["party_number"])} for r in rows],
        "meta": {**meta, "total": len(rows)},
    }


def directory_entries(code, filters):
    party, rows = read_directory(code)
    needle = filters.get("q", "").casefold()
    kind = filters.get("kind")
    period = str(filters.get("year", ""))
    if "month" in filters:
        period += f"-{filters['month']:02d}"
    visible = [row for row in rows if matches_period(row, kind, period)]
    if needle:
        visible = [row for row in visible if any(needle in str(row.get(k) or "").casefold() for k in SEARCH_FIELDS)]
    return party, visible


def matches_period(row, kind, period):
    if kind in EVENT_FIELDS:
        amount_key, date_key = EVENT_FIELDS[kind]
        return row[amount_key] is not None and (not period or (row[date_key] or "").startswith(period))
    if not period:
        return True
    dates = [row[k] for k in ("business_date", "invoice_date", "payment_date") if row[k]]
    if kind == "balance":
        return any(day[:len(period)] <= period for day in dates)
    return any(day.startswith(period) for day in dates)
