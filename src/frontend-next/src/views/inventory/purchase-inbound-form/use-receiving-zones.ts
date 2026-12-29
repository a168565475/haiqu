import { computed, reactive, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { MaterialReceivingOptions } from '@/types/inventory';
import type { ReceivingLine, ReceivingMode, ReceivingRow } from './receiving-line';

interface ZoneContext {
  options: Ref<MaterialReceivingOptions>;
  rows: Ref<ReceivingRow[]>;
  selectedRows: Readonly<Ref<ReceivingRow[]>>;
  mode: Readonly<Ref<ReceivingMode>>;
  materialSection: Readonly<Ref<string | undefined>>;
  /** 正在读取、提交或没有权限时不能改 */
  editable: Readonly<Ref<boolean>>;
}

type Placement = Pick<ReceivingRow, 'warehouseId' | 'zoneId'>;

const categoryOf = (row: ReceivingRow) => row.line.category?.trim() || '未分类';

const messages = {
  nothing: '请先勾选物料。',
  category: '当前分类没有已勾选物料。',
  mismatch: '所选仓库与勾选材料的原料或半成品状态不匹配。'
};

/** 每行的材料仓、库区，以及「批量设置」 */
export function useReceivingZones(context: ZoneContext) {
  const { options, rows, selectedRows, mode, materialSection, editable } = context;
  const bulk = reactive({ category: '', warehouseId: '', zoneId: '' });

  const warehouseZones = (warehouseId: string) => options.value.zones.filter(zone => zone.warehouse === warehouseId);

  /** 半成品只能进半成品仓，其余进材料仓；旧仓库没有类型时不限制 */
  function rowWarehouses(line: ReceivingLine) {
    const type = line.material_selection_snapshot?.processing_state === 'PROCESSED' ? 'SEMI_FINISHED' : 'MATERIAL';
    return options.value.warehouses.filter(warehouse => !warehouse.warehouse_type || warehouse.warehouse_type === type);
  }

  function hasZone({ warehouseId, zoneId }: Placement): boolean {
    return (
      options.value.warehouses.some(warehouse => warehouse.id === warehouseId) &&
      warehouseZones(warehouseId).some(zone => zone.id === zoneId)
    );
  }
  const validRowWarehouse = (row: ReceivingRow) =>
    rowWarehouses(row.line).some(warehouse => warehouse.id === row.warehouseId);
  const validRowZone = (row: ReceivingRow) => hasZone(row) && validRowWarehouse(row);

  function rowWarehouseChanged(row: ReceivingRow) {
    const zones = warehouseZones(row.warehouseId);
    row.zoneId = zones.length === 1 ? zones[0].id : '';
  }

  /** 仓库和库区合成一个位置来选：这样料带出的仓库排最前 */
  function rowPlaces(line: ReceivingLine): { zoneId: string; label: string }[] {
    const suggested = line.suggested_warehouse_id;
    return [...rowWarehouses(line)]
      .sort((left, right) => Number(right.id === suggested) - Number(left.id === suggested))
      .flatMap(warehouse =>
        warehouseZones(warehouse.id).map(zone => ({
          zoneId: zone.id,
          label: `${warehouse.warehouse_name} / ${zone.zone_name}`
        }))
      );
  }
  const placeLabel = (zoneId?: string | null) => {
    const zone = options.value.zones.find(item => item.id === zoneId);
    const warehouse = options.value.warehouses.find(item => item.id === zone?.warehouse);
    return [warehouse?.warehouse_name, zone?.zone_name].filter(Boolean).join(' / ');
  };
  function setRowPlace(row: ReceivingRow, zoneId: string) {
    const zone = options.value.zones.find(item => item.id === zoneId);
    if (!zone || !rowPlaces(row.line).some(place => place.zoneId === zoneId)) return;
    row.warehouseId = zone.warehouse;
    row.zoneId = zone.id;
  }

  /** 仓库或库区已停用时清掉，再按物料的建议仓补上 */
  function settleRowZone(row: ReceivingRow) {
    const suggested = row.line.suggested_warehouse_id;
    if (!options.value.warehouses.some(warehouse => warehouse.id === row.warehouseId)) row.warehouseId = '';
    if (!hasZone(row)) row.zoneId = '';
    if (!row.warehouseId && suggested) {
      const allowed = rowWarehouses(row.line).some(warehouse => warehouse.id === suggested);
      if (allowed && warehouseZones(suggested).length) row.warehouseId = suggested;
    }
    if (row.zoneId || !validRowWarehouse(row)) return;
    // 品名上设了几楼的用品名的；没设的，仓库只有一个库区就自动带出
    const place = row.line.suggested_zone_id;
    if (place && warehouseZones(row.warehouseId).some(zone => zone.id === place)) row.zoneId = place;
    else rowWarehouseChanged(row);
  }

  const bulkCategories = computed(() => [...new Set(rows.value.map(categoryOf))]);
  const bulkSelectedRows = computed(() =>
    selectedRows.value.filter(row => !bulk.category || categoryOf(row) === bulk.category)
  );
  const bulkApplyLabel = computed(() => {
    if (mode.value !== 'SAMPLE') return '应用到已勾选';
    return bulk.category ? '应用到当前分类' : '应用到全部';
  });
  /** 只列所选物料都能进的仓库 */
  const bulkWarehouses = computed(() => {
    if (!bulkSelectedRows.value.length) return [];
    return options.value.warehouses.filter(warehouse =>
      bulkSelectedRows.value.every(row => rowWarehouses(row.line).some(allowed => allowed.id === warehouse.id))
    );
  });
  const bulkWarehouseHint = computed(() => {
    if (!bulkSelectedRows.value.length || bulkWarehouses.value.length) return '';
    return '勾选物料没有共同可用仓库，请逐行分配仓库和库区。';
  });
  const bulkZones = computed(() => warehouseZones(bulk.warehouseId));
  const bulkReadyToApply = computed(
    () => editable.value && hasZone(bulk) && bulkWarehouses.value.some(warehouse => warehouse.id === bulk.warehouseId)
  );

  function bulkWarehouseChanged() {
    bulk.zoneId = bulkZones.value.length === 1 ? bulkZones.value[0].id : '';
  }

  /** 按分区收货时，明细都在同一个仓就把它带到批量栏 */
  const commonWarehouseId = computed(() => {
    if (!materialSection.value || mode.value === 'SAMPLE') return '';
    const selected = bulkSelectedRows.value;
    const id = selected[0]?.warehouseId;
    const shared =
      id &&
      selected.every(row => row.warehouseId === id) &&
      bulkWarehouses.value.some(warehouse => warehouse.id === id) &&
      warehouseZones(id).length > 0;
    return shared ? id : '';
  });

  watch([bulkWarehouses, commonWarehouseId], ([warehouses, common], [, previous]) => {
    if (bulk.warehouseId && !warehouses.some(warehouse => warehouse.id === bulk.warehouseId)) {
      bulk.warehouseId = '';
      bulk.zoneId = '';
    }
    // 只跟随明细的共同仓库，批量栏手动改选后不覆盖，也不反写明细
    if (bulk.warehouseId === common || (bulk.warehouseId && bulk.warehouseId !== previous)) return;
    bulk.warehouseId = common;
    bulkWarehouseChanged();
  });

  function bulkProblem(): string {
    if (!hasZone(bulk)) return '请先完整选择材料仓和库区。';
    if (!selectedRows.value.length) return messages.nothing;
    if (!bulkSelectedRows.value.length) return messages.category;
    const mismatched = bulkSelectedRows.value.some(
      row => !rowWarehouses(row.line).some(warehouse => warehouse.id === bulk.warehouseId)
    );
    return mismatched ? messages.mismatch : '';
  }

  function applyBulkZone() {
    if (!editable.value) return;
    const problem = bulkProblem();
    if (problem) {
      ElMessage.warning(problem);
      return;
    }
    bulkSelectedRows.value.forEach(row => {
      row.warehouseId = bulk.warehouseId;
      row.zoneId = bulk.zoneId;
    });
  }

  /** 刷新后批量栏的分类、库区若已不存在，一并清掉 */
  function settleBulkCategory() {
    if (!bulkCategories.value.includes(bulk.category)) bulk.category = '';
  }
  function settleBulkZone() {
    if (bulk.zoneId && !hasZone(bulk)) bulkWarehouseChanged();
  }

  return {
    bulk,
    bulkCategories,
    bulkApplyLabel,
    bulkWarehouses,
    bulkWarehouseHint,
    bulkZones,
    bulkReadyToApply,
    bulkWarehouseChanged,
    applyBulkZone,
    settleBulkCategory,
    settleBulkZone,
    settleRowZone,
    warehouseZones,
    rowWarehouses,
    rowWarehouseChanged,
    rowPlaces,
    placeLabel,
    setRowPlace,
    validRowWarehouse,
    validRowZone
  };
}
