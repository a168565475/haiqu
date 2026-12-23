import { compactDecimal } from '@/utils/compactDecimal';
import { decimalUnits } from '@/utils/outsourcingQuantities';
import type { ReturnReceivingZone, ReturnRegistration, ReturnSource } from '@/types/materialReturn';

export type ReturnDraftLine = ReturnSource & { quantity: string; zoneKey: string; weight_quantity: string };

/** 未审核的领料没有出库余额，能登记的前提是有可用的收货库区 */
export function canSelect(row: ReturnSource) {
  if (row.source_kind === 'REGISTER') return row.available_quantity === null && Boolean(row.receiving_zones?.length);
  return (decimalUnits(row.available_quantity) ?? 0n) > 0n;
}

/** 同一库区可能有多个采购批次，要分开选 */
export const zoneKey = (zone: ReturnReceivingZone) => (zone.batch_id ? `${zone.id}/${zone.batch_id}` : zone.id);

export const zoneLabel = (zone: ReturnReceivingZone) =>
  `${zone.warehouse_name} / ${zone.zone_name}${zone.batch_label ? ` · ${zone.batch_label}` : ''}`;

export const selectedZone = (row: ReturnDraftLine) =>
  row.source_kind === 'REGISTER' ? row.receiving_zones?.find(zone => zoneKey(zone) === row.zoneKey) : undefined;

export const requiresWeight = (row: ReturnDraftLine) => Boolean(selectedZone(row)?.requires_weight);

export function selectZone(row: ReturnDraftLine, key: string) {
  row.zoneKey = key;
  if (!requiresWeight(row)) row.weight_quantity = '';
}

export function newLine(row: ReturnSource): ReturnDraftLine {
  const only = row.receiving_zones?.length === 1 ? row.receiving_zones[0] : undefined;
  return { ...row, quantity: '', weight_quantity: '', zoneKey: only ? zoneKey(only) : '' };
}

/** 重新读取后按最新可退数量更新，填过的数量保留 */
export function refreshLine(row: ReturnDraftLine, latest?: ReturnSource): ReturnDraftLine {
  const changed = {
    available_quantity: '0',
    receiving_zones: [],
    limit_reason: '原领料行已发生变更，请移除后重新选择。'
  };
  const updated: ReturnDraftLine = { ...row, ...(latest ?? changed) };
  if (row.source_kind === 'REGISTER') selectZone(updated, selectedZone(updated) ? row.zoneKey : '');
  return updated;
}

function registrationError(row: ReturnDraftLine) {
  if (!canSelect(row)) return row.limit_reason || '没有可用的收货库区。';
  if (!selectedZone(row)) return '请选择收货库区。';
  if (requiresWeight(row) && (decimalUnits(row.weight_quantity) ?? 0n) <= 0n) {
    return '请填写大于零的实收重量（kg），最多四位小数。';
  }
  return '';
}

export function lineError(row: ReturnDraftLine) {
  const quantity = decimalUnits(row.quantity);
  if (quantity === null || quantity === undefined || quantity <= 0n) return '请填写大于零的数量，最多四位小数。';
  if (row.integer_required && quantity % 10000n !== 0n) return '请填写正整数。';
  if (row.source_kind === 'REGISTER') return registrationError(row);
  if (quantity > (decimalUnits(row.available_quantity) ?? 0n)) {
    return `最多可退 ${compactDecimal(row.available_quantity)} ${row.unit}。`;
  }
  return '';
}

export function payloadLine(row: ReturnDraftLine): ReturnRegistration['lines'][number] {
  const zone = selectedZone(row);
  return {
    source_id: row.source_id,
    quantity: row.quantity.trim(),
    ...(zone ? { zone_id: zone.id } : {}),
    ...(zone?.batch_id ? { batch_id: zone.batch_id } : {}),
    ...(zone?.requires_weight ? { weight_quantity: row.weight_quantity.trim() } : {})
  };
}
