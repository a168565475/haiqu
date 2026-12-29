"""导入业务部的供应商名单。同名的不覆盖，只列出来。"""
import json
import re
from collections import OrderedDict
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction

from apps.files.uploads import save_scanned_image
from apps.organizations.models import Employee

from .files import FOLDER
from .models import BizSupplier, BizSupplierPhoto, BizUpload
from .sheet_reader import read_pictures, read_rows
from .suppliers import clean_name

HEADERS = {"录入采购": "recorder", "供应商名称": "full_name", "地址": "address", "联系人": "contact", "联系电话": "phone", "微信": "wechat",
           "工厂面积": "factory_area", "擅长产品": "strengths", "品质": "quality", "价格": "price", "交期": "delivery", "配合度": "cooperation",
           "备注": "remark"}
RATINGS = ("quality", "price", "delivery", "cooperation")
SUFFIX = re.compile(r"(股份)?(有限责任公司|有限公司|公司|厂)$")
TRADE = re.compile(r"(户外|休闲|旅游|工贸|贸易|机械|家居|家具|木业|伞业|布艺|纺织品|工艺品|五金制品|金属制品|橡胶科技|电子科技|科技|加工|用品|有品|椅)+$")
PLACE = re.compile(r"^(浙江|江苏|山东|福建|广东|河南|安徽|永康市?|武义县?|金华市?|东阳市?|义乌市?|兰溪市?|缙云县?|青田县?|丽水市?|绍兴市?(上虞)?|临海市?|台州市?"
                   r"|温州市?|乐清市?|宁波市?|丹阳市?|张家港市?|宿迁市?|商丘市?|亳州市?|霸州市?|赣州市?|青岛市?|漳州市龙文区|漳州市?)")


def short_name(full_name):
    """永康市某某工贸有限公司 → 某某。去完不足两个字就不猜。"""
    name = TRADE.sub("", SUFFIX.sub("", full_name))
    shorter = PLACE.sub("", name)
    if not shorter:  # 去完只剩地名
        return ""
    return shorter if len(shorter) >= 2 else (name if len(name) >= 2 else "")


def stars(text):
    return str(text or "").count("★") or None


def plan(path, names_file=None):
    """names_file：{"表里写的名字": {"full_name": ..., "short_name": ...}}，把简写补成全称。"""
    fixes = json.loads(Path(names_file).read_text(encoding="utf-8")) if names_file else {}
    (_, header), *rows = read_rows(path)
    columns = {letter: HEADERS[title] for letter, title in header.items() if title in HEADERS}
    pictures = {}
    for number, content in read_pictures(path):
        pictures.setdefault(number, []).append(content)
    merged, repeated = OrderedDict(), []
    for number, cells in rows:
        data = {field: " ".join(cells.get(letter, "").split()) for letter, field in columns.items()}
        written = clean_name(data.get("full_name"))
        if not written:
            continue
        fix = fixes.get(written, {})
        data["full_name"] = fix.get("full_name", written)
        data["short_name"] = fix.get("short_name") or short_name(data["full_name"])
        data |= {name: stars(data.get(name)) for name in RATINGS}
        data["pictures"] = pictures.get(number, [])
        if (first := merged.get(data["full_name"])) is not None:
            repeated.append(data["full_name"])
            extra = "，".join(text for text in (data.get("contact"), data.get("phone"), data.get("factory_area") and f"面积 {data['factory_area']}") if text)
            first["remark"] = "；".join(text for text in (first.get("remark"), extra and f"名单里还有一条：{extra}") if text)
            continue
        merged[data["full_name"]] = data
    existing = set(BizSupplier.objects.filter(full_name__in=merged).values_list("full_name", flat=True))
    return {"fresh": [row for name, row in merged.items() if name not in existing], "existing": sorted(existing), "repeated": repeated,
            "not_full": [name for name in merged if not SUFFIX.search(name)]}


@transaction.atomic
def execute(result):
    people = {row.display_name: row for row in Employee.objects.filter(archived_at__isnull=True)}
    for row in result["fresh"]:
        recorder, images = row.pop("recorder", ""), row.pop("pictures")
        employee = people.get(recorder)
        supplier = BizSupplier.objects.create(**row, recorded_by=employee, recorded_by_name=recorder)
        for position, content in enumerate(images):
            suffix, kind = ("png", "image/png") if content.startswith(b"\x89PNG") else ("jpg", "image/jpeg")
            file = save_scanned_image(SimpleUploadedFile(f"产品照片.{suffix}", content, kind), employee, storage_folder=FOLDER)
            BizUpload.objects.create(file=file, uploaded_by=employee)
            BizSupplierPhoto.objects.create(supplier=supplier, file=file, position=position)
