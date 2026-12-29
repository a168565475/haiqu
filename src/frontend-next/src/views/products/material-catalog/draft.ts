import type { MaterialAttributeValue, MaterialCatalog, MaterialCatalogDraft } from '@/types/materialCatalog';

/** 整档保存的内容；selectable 是读取时附带的，不提交 */
export function draftPayload(item: MaterialCatalog): MaterialCatalogDraft {
  return {
    name: item.name,
    spray_enabled: item.spray_enabled,
    base_warehouse_id: item.base_warehouse_id || null,
    base_zone_id: item.base_zone_id || null,
    semi_warehouse_id: item.semi_warehouse_id || null,
    values: item.values.map(({ selectable: _selectable, ...value }) => value),
    units: item.units.map(({ id, scope, unit_name }) => ({ id, scope, unit_name }))
  };
}

/** 比较有没有改动；选项顺序不算改动 */
export function serializeDraft(item: MaterialCatalog) {
  const payload = draftPayload(item);
  payload.values.sort((left, right) => left.id.localeCompare(right.id));
  payload.units.sort((left, right) => left.id.localeCompare(right.id));
  return JSON.stringify(payload);
}

export function colorMetadata(color: MaterialAttributeValue) {
  const name = (color.color_name ?? color.value).trim();
  if (!name) throw new Error('请输入颜色。');
  return {
    value: name,
    color_name: name,
    color_card: (color.color_card ?? '').trim(),
    color_code: (color.color_code ?? '').trim(),
    product_color_id: color.product_color_id ?? null
  };
}
