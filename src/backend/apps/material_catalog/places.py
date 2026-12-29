"""品名放在哪个仓、几楼（库区）。收货按品名带出；没设过的，第一次收货选了就记住。"""
from collections import Counter

from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.audit import write_audit_log
from apps.inventory.models import WarehouseZone

from .models import MaterialCatalog
from .snapshots import renamed_catalogs


def raw_zones():
    """原料能放的地方：启用的材料仓里启用的库区。"""
    return WarehouseZone.objects.filter(status="ACTIVE", warehouse__status="ACTIVE", warehouse__warehouse_type="MATERIAL")


def zone_label(zone):
    return f"{zone.warehouse.warehouse_name} / {zone.zone_name}"


def place_options():
    return [{"id": str(zone.pk), "warehouse_id": str(zone.warehouse_id), "label": zone_label(zone)}
            for zone in raw_zones().select_related("warehouse").order_by("warehouse__warehouse_number", "zone_name", "pk")]


def catalog_places(catalogs):
    """品名对应的库区。只设了仓库的，这个仓只有一个库区就是它；有几个的说不准，不带。"""
    zones = {zone.pk: zone for zone in raw_zones().select_related("warehouse")}
    by_warehouse = {}
    for zone in zones.values():
        by_warehouse.setdefault(zone.warehouse_id, []).append(zone)
    places = {}
    for catalog in catalogs:
        only = by_warehouse.get(catalog.base_warehouse_id, [])
        zone = zones.get(catalog.base_zone_id) or (only[0] if len(only) == 1 and not catalog.base_zone_id else None)
        if zone:
            places[catalog.pk] = zone
    return places


def places_in_documents(catalog_ids):
    """单子上挂的品名放在哪，键是单子上的编号。旧品名改用了新品名的，看新品名；没有新品名的看它自己。"""
    ids = {str(pk) for pk in catalog_ids if pk}
    renamed = renamed_catalogs(ids)
    current = {pk: renamed.get(pk, pk) for pk in ids}
    places = {str(pk): zone for pk, zone in catalog_places(
        MaterialCatalog.objects.filter(pk__in=set(current.values()))).items()}
    return {pk: places[now] for pk, now in current.items() if now in places}


def floor_zones(category_keys):
    """这几类料各有哪几层、每层是哪个库区，照品名上设的算；同一层有几个库区时取品名最多的那个。

    只设了仓库的，这个仓的每一层都算上。
    """
    zones = {zone.pk: zone for zone in raw_zones()}
    counts = {key: Counter() for key in category_keys}
    for key, zone_id, warehouse_id in MaterialCatalog.objects.filter(
        category_key__in=category_keys, archived_at__isnull=True,
    ).order_by().values_list("category_key", "base_zone_id", "base_warehouse_id"):
        if zone_id in zones:
            counts[key][zone_id] += 1
        elif warehouse_id:
            counts[key].update(pk for pk, zone in zones.items() if zone.warehouse_id == warehouse_id)
    floors = []
    for key in category_keys:
        best = {}
        for pk, _ in sorted(counts[key].items(), key=lambda item: (-item[1], str(item[0]))):
            best.setdefault(zones[pk].zone_name, pk)
        floors.extend({"material_section": key, "floor": name, "zone_id": str(best[name])} for name in sorted(best))
    return floors


def resolve_place(catalog, data):
    """保存时把楼层和仓库对上：选了楼层，仓库跟着走；只换了仓库，原来的楼层作废。"""
    if "base_zone_id" not in data:
        kept = catalog.base_zone if catalog.base_zone_id else None
        same = kept is not None and kept.warehouse_id == data["base_warehouse_id"]
        return {**data, "base_zone_id": kept.pk if same else None}
    if data["base_zone_id"] is None:
        return data
    zone = raw_zones().filter(pk=data["base_zone_id"]).first()
    if zone is None:
        raise ValidationError({"base_zone_id": "请选择启用的材料仓库区。"})
    return {**data, "base_warehouse_id": zone.warehouse_id}


@transaction.atomic
def set_places(*, catalog_ids, zone_id, request):
    """一批品名一起设放在哪。"""
    zone = raw_zones().select_related("warehouse").filter(pk=zone_id).first()
    if zone is None:
        raise ValidationError({"zone_id": "请选择启用的材料仓库区。"})
    catalogs = list(MaterialCatalog.objects.select_for_update().filter(
        pk__in=catalog_ids, archived_at__isnull=True).order_by("pk"))
    if len(catalogs) != len(set(catalog_ids)):
        raise NotFound("有品名已经不在了，请刷新后重新选择。")
    if any(catalog.category_key == "FABRIC_SEMI" for catalog in catalogs):
        raise ValidationError({"catalog_ids": "委外布面放在半成品仓，不在这里设。"})
    for catalog in catalogs:
        _save_place(catalog, zone, "PLACE_SET", request, warehouse_id=zone.warehouse_id)
    return len(catalogs)


@transaction.atomic
def move_place(*, catalog_id, zone_id, request):
    """收货时发现放错层，改成以后都放这里；返回真正改了的品名。

    换了仓库的，默认仓库留空：原来那个仓里还有的货，照样能发出去。
    """
    zone = raw_zones().select_related("warehouse").filter(pk=zone_id).first()
    if zone is None:
        raise ValidationError({"zone_id": "请选择启用的材料仓库区。"})
    current = renamed_catalogs([catalog_id]).get(str(catalog_id), str(catalog_id))
    catalog = MaterialCatalog.objects.select_for_update().filter(pk=current).first()
    if catalog is None:
        raise NotFound("这个品名已经不在了，请刷新后重新选择。")
    if catalog.base_zone_id != zone.pk:
        same = catalog.base_warehouse_id == zone.warehouse_id
        _save_place(catalog, zone, "PLACE_MOVED", request, warehouse_id=zone.warehouse_id if same else None)
    return catalog


def _save_place(catalog, zone, action, request, *, warehouse_id):
    before = {"base_warehouse_id": catalog.base_warehouse_id, "base_zone_id": catalog.base_zone_id}
    catalog.base_zone = zone
    catalog.base_warehouse_id = warehouse_id
    catalog.save(update_fields=["base_zone", "base_warehouse", "updated_at"])
    write_audit_log(object_type="MATERIAL_CATALOG", object_id=catalog.pk, action=action,
                    actor_employee=getattr(request, "employee", None), before_data=before,
                    after_data={"name": catalog.name, "place": zone_label(zone),
                                "base_warehouse_id": catalog.base_warehouse_id, "base_zone_id": zone.pk}, request=request)


def learn_places(lines, request):
    """收货时选的位置记到品名上。只补没设过的；设过的临时放别处，不改品名。

    单子上挂的是旧品名，就记到它现在用的品名上。
    仓库没设的只记库区，不替人限定默认仓库：材料收发会按默认仓库拦截。
    """
    chosen = {}
    for line in lines:
        selected = line.material_selection_snapshot
        if line.material_catalog_id and line.zone_id and isinstance(selected, dict) and selected.get("processing_state") == "RAW":
            chosen.setdefault(str(line.material_catalog_id), line.zone)
    if not chosen:
        return
    renamed = renamed_catalogs(chosen)
    chosen = {renamed.get(pk, pk): zone for pk, zone in chosen.items()}
    # 收发是先锁品名再锁库区，这里已经锁着库区；别人正在改的品名这次不记，下次收货再记。
    catalogs = list(MaterialCatalog.objects.select_for_update(skip_locked=True).filter(
        pk__in=chosen, base_zone__isnull=True).order_by("pk"))
    known = catalog_places(catalogs)
    for catalog in catalogs:
        zone = chosen[str(catalog.pk)]
        if catalog.pk in known or zone.warehouse.warehouse_type != "MATERIAL":
            continue
        if catalog.base_warehouse_id in (None, zone.warehouse_id):
            _save_place(catalog, zone, "PLACE_LEARNED", request, warehouse_id=catalog.base_warehouse_id)
