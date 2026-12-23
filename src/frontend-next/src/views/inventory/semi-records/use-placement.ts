import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import type { SemiReceiptRecord } from '@/types/internalReceipt';

interface Place {
  warehouse: string;
  zone: string;
}

/** 确认入库前给这一单选仓库和库区。车缝合单统一选一处，裁剪合单可以逐色改 */
export function usePlacement(detail: Ref<SemiReceiptRecord | null>, enabled: () => boolean) {
  const warehouseId = ref('');
  const zoneId = ref('');
  const placements = ref<Record<string, Place>>({});

  const warehousePlacement = computed(
    () => enabled() && detail.value?.status === 'PENDING' && detail.value.source === 'INTERNAL'
  );
  const sharedSewingPlacement = computed(
    () =>
      warehousePlacement.value && detail.value?.plan_category === 'SEWING' && Boolean(detail.value.batch_items?.length)
  );
  const differentSewingZones = computed(
    () => sharedSewingPlacement.value && new Set(detail.value?.batch_items?.map(item => item.zone_id || '')).size > 1
  );
  const warehouseOptions = computed(() =>
    Array.from(new Map((detail.value?.zones || []).map(zone => [zone.warehouse_id, zone.warehouse] as const)))
  );
  const zonesFor = (warehouse: string) => detail.value?.zones?.filter(zone => zone.warehouse_id === warehouse) || [];
  const zoneOptions = computed(() => zonesFor(warehouseId.value));

  const hasSelectedZone = computed(() => {
    const items = detail.value?.batch_items;
    if (!items?.length || sharedSewingPlacement.value) {
      return zoneOptions.value.some(zone => zone.id === zoneId.value) && (!items || items.every(item => item.etag));
    }
    return items.every(item => {
      const place = placements.value[item.id];
      return item.etag && place && zonesFor(place.warehouse).some(zone => zone.id === place.zone);
    });
  });

  function applyPlace(warehouse: string, zone: string) {
    warehouseId.value = warehouse;
    zoneId.value = zone;
    for (const place of Object.values(placements.value)) Object.assign(place, { warehouse, zone });
  }

  function clearPlacement() {
    warehouseId.value = '';
    zoneId.value = '';
    placements.value = {};
  }

  /** 合单表头沿用首张单的库区，只能预选所有原单一致的仓和库区 */
  function presetShared(record: SemiReceiptRecord) {
    const saved = (record.batch_items || []).map(item => record.zones?.find(zone => zone.id === item.zone_id));
    const first = saved[0];
    if (!first || !saved.every(zone => zone?.warehouse_id === first.warehouse_id)) return;
    warehouseId.value = first.warehouse_id;
    if (!differentSewingZones.value) zoneId.value = first.id;
  }

  /** 带出单据原来的库区；裁片单没有库区时带出裁剪布面仓 */
  function presetPlacement(record: SemiReceiptRecord) {
    if (sharedSewingPlacement.value) {
      presetShared(record);
      return;
    }
    const { zones } = record;
    const savedZone = zones?.find(zone => zone.id === record.zone_id);
    const cuttingZone = record.status === 'PENDING' && record.plan_category === 'CUTTING' ? zones?.[0] : undefined;
    const initialZone = savedZone ?? cuttingZone;
    if (initialZone) {
      warehouseId.value = initialZone.warehouse_id;
      if (savedZone || zones?.length === 1) zoneId.value = initialZone.id;
    }
    for (const item of record.batch_items || []) {
      const saved = zones?.find(zone => zone.id === item.zone_id);
      placements.value[item.id] = {
        warehouse: saved?.warehouse_id || warehouseId.value,
        zone: saved?.id || zoneId.value
      };
    }
  }

  const zoneOf = (item: SemiReceiptRecord) =>
    sharedSewingPlacement.value ? zoneId.value : placements.value[item.id]!.zone;

  return {
    warehouseId,
    zoneId,
    placements,
    warehousePlacement,
    sharedSewingPlacement,
    differentSewingZones,
    warehouseOptions,
    zoneOptions,
    zonesFor,
    hasSelectedZone,
    applyPlace,
    clearPlacement,
    presetPlacement,
    zoneOf
  };
}

export type Placement = ReturnType<typeof usePlacement>;
