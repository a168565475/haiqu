import { pipeMeters, pipeRootError } from '@/utils/pipeQuantities';
import type { MaterialReceivingOptions } from '@/types/inventory';
import {
  FIELD_LABELS,
  catalogKey,
  hasField,
  selectedColor,
  selectionFields,
  tubeLengthMeters,
  unitsFor,
  validValue,
  valuesFor
} from './transfer-row';
import type { CatalogCategory, TransferRow } from './transfer-row';

export interface TransferSources {
  categories: CatalogCategory[];
  options: MaterialReceivingOptions;
}

/** 每种模板必须填的属性 */
const REQUIRED_ATTRIBUTES: Record<string, string[]> = {
  TUBE: ['material', 'shape', 'section_size', 'thickness'],
  FABRIC: ['material', 'fabric_spec', 'width', 'color']
};
/** 至少填一项，才能分清是哪一种材料 */
const IDENTITY_ATTRIBUTES: Record<string, string[]> = {
  HARDWARE: ['specification', 'size', 'thread'],
  PLASTIC: ['specification', 'model', 'size'],
  CARTON: ['size', 'model'],
  BAG: ['size', 'model'],
  PACKAGING_GENERAL: ['specification', 'model'],
  TAPE: ['specification', 'width'],
  COTTON: ['specification', 'thickness', 'width'],
  AUXILIARY_GENERAL: ['specification']
};

/** 不选就保存不了的属性 */
export const mustChoose = (row: TransferRow, key: string) =>
  (REQUIRED_ATTRIBUTES[row.catalog?.template_key ?? ''] ?? []).includes(key);

/** 几项里至少选一项才能保存的属性 */
export const identityFields = (row: TransferRow) => IDENTITY_ATTRIBUTES[row.catalog?.template_key ?? ''] ?? [];

/** 原料管理里没配全、这里没法选的属性 */
export function configurationError(row: TransferRow, categories: CatalogCategory[]): string {
  if (!row.catalog || !row.selectionOptions || row.selectionLoading) return '';
  const fields = selectionFields(row, categories);
  const template = row.catalog.template_key;
  const labelOf = (key: string) => fields.find(field => field.key === key)?.label || FIELD_LABELS[key] || key;
  const missing = (REQUIRED_ATTRIBUTES[template] ?? [])
    // 规格要先选形状才有，形状没选时不能说规格没配置
    .filter(key => key !== 'section_size' || valuesFor(row, 'shape').includes(row.attributes.shape || ''))
    .filter(key => !valuesFor(row, key).length)
    .map(labelOf);
  const identityKeys = identityFields(row);
  const choices = fields.filter(field => identityKeys.includes(field.key));
  if (
    choices.length &&
    !identityKeys.some(key =>
      identityAvailable(
        row,
        key,
        choices.map(field => field.key)
      )
    )
  ) {
    missing.push(choices.map(field => labelOf(field.key)).join('或'));
  }
  if (!unitsFor(row).length) missing.push(row.category === 'tube' ? '单位「根」' : '单位');
  return missing.length ? `请在原料管理为「${row.catalog.name}」配置${missing.join('、')}` : '';
}

function identityAvailable(row: TransferRow, key: string, choices: string[]): boolean {
  const values = valuesFor(row, key);
  if (choices.includes(key) && values.length) return true;
  const current = row.attributes[key] || '';
  return validValue(current) && values.includes(current);
}

function catalogError(row: TransferRow, categories: CatalogCategory[]): string {
  if (row.selectionLoading) return '正在加载品名属性';
  if (row.selectionError) return row.selectionError;
  if (!row.catalogId || !row.catalog) return '请选择品名';
  if (row.catalog.id !== row.catalogId || row.catalog.category_key !== catalogKey(row)) {
    return '品名与当前分区不一致，请重选';
  }
  if (!row.selectionOptions) return '品名属性未加载，请重新选择品名';
  return configurationError(row, categories);
}

function attributeError(row: TransferRow, categories: CatalogCategory[]): string {
  const template = row.catalog!.template_key;
  const filled = (key: string) => validValue(row.attributes[key] || '');
  if (!(REQUIRED_ATTRIBUTES[template] ?? []).every(filled)) return '请补全必要属性';
  if (row.category === 'tube' && !tubeLengthMeters(row)) return '请填写有效的单根长度（米）';
  const identityKeys = IDENTITY_ATTRIBUTES[template];
  if (identityKeys && !identityKeys.some(filled)) return '请选择实际规格、尺寸或型号';
  const outdated = Object.entries(row.attributes).some(([key, value]) => {
    if (!value.trim() || key === 'length') return false;
    return !hasField(row, key, categories) || !valuesFor(row, key).includes(value);
  });
  if (outdated) return '所选属性已失效，请重新选择';
  return row.category === 'fabric' && !selectedColor(row) ? '请选择完整的面料颜色' : '';
}

function placeError(row: TransferRow, { warehouses, zones }: MaterialReceivingOptions): string {
  if (!unitsFor(row).some(unit => unit.id === row.unitId)) return '请选择有效单位';
  const known = (id: string) => warehouses.some(warehouse => warehouse.id === id);
  const base = row.catalog!.base_warehouse_id;
  if (base && !known(base)) return '品名默认仓库不可用，请核实配置后刷新';
  if (base && row.warehouseId !== base) return '品名默认仓库已变化，请刷新页面后重试';
  if (!known(row.warehouseId)) return '请选择有效仓库';
  const zoned = zones.some(zone => zone.id === row.zoneId && zone.warehouse === row.warehouseId);
  return zoned ? '' : '请选择仓库和库区';
}

function quantityError(row: TransferRow): string {
  if (row.category === 'tube') {
    const rootError = pipeRootError(row.quantity);
    if (rootError) return rootError;
    return Number(pipeMeters(row.quantity, row.rawLength)) > 0 ? '' : '请填写有效的单根长度（米）';
  }
  const unitName = unitsFor(row).find(unit => unit.id === row.unitId)?.unit_name ?? '';
  if (['根', '支', '套'].includes(unitName) && !Number.isInteger(Number(row.quantity))) {
    return '根、支、套的数量须为整数';
  }
  const valid = /^\d{1,14}(\.\d{1,4})?$/.test(row.quantity) && Number(row.quantity) > 0;
  return valid ? '' : '数量须大于 0，最多四位小数';
}

/** 一行还差什么；按填写顺序只报第一个问题 */
export function transferRowError(row: TransferRow, { categories, options }: TransferSources): string {
  return (
    catalogError(row, categories) || attributeError(row, categories) || placeError(row, options) || quantityError(row)
  );
}
