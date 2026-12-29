<script setup lang="ts">
import { computed, ref } from 'vue';
import { isFutureDay } from '../receiving-date';
import { useInboundFormContext } from '../form-context';
import type { SupplierOption } from '../use-receiving-pick';
import SupplierSelect from './supplier-select.vue';

/** 到货日期、没下单的一次选好供应商，以及把同一个位置一次填到多行 */
const {
  isDirect,
  pick,
  setUnorderedSupplier,
  validRowZone,
  rowPlaces,
  setRowPlace,
  form,
  locked,
  rows,
  selectedRows,
  bulk,
  bulkCategories,
  bulkWarehouses,
  bulkZones,
  bulkApplyLabel,
  bulkReadyToApply,
  bulkWarehouseHint,
  bulkWarehouseChanged,
  applyBulkZone
} = useInboundFormContext();

/** 没下单的有两样以上，才值得一次选 */
const unordered = computed(() => (isDirect ? pick.unorderedRows(rows.value) : []));
const sharedSupplier = ref('');
/** 以前供过的在前，其他在后 */
const order = (label: string) => (label === '其他供应商' ? 1 : 0);
/** 每样料能选的合在一起：以前供过其中任何一样的排前面 */
const sharedGroups = computed(() => {
  const groups = new Map<string, SupplierOption[]>();
  const seen = new Set<string>();
  const all = unordered.value.flatMap(row => pick.supplierGroups(row.line));
  const labels = [...new Set(all.map(group => group.label))].sort((left, right) => order(left) - order(right));
  labels.forEach(label => {
    all
      .filter(group => group.label === label)
      .flatMap(group => group.options)
      .forEach(item => {
        if (seen.has(item.id)) return;
        seen.add(item.id);
        groups.set(label, [...(groups.get(label) ?? []), item]);
      });
  });
  return [...groups].map(([label, options]) => ({ label, options }));
});

/** 位置大多自动带出，剩下没带出来的有两样以上，就一次选好 */
const unplaced = computed(() => (isDirect ? selectedRows.value.filter(row => !validRowZone(row)) : []));
const sharedPlaces = computed(() => {
  const places = new Map(unplaced.value.flatMap(row => rowPlaces(row.line)).map(item => [item.zoneId, item]));
  return [...places.values()];
});
const placeRows = (zoneId: string) => unplaced.value.forEach(row => setRowPlace(row, zoneId));
</script>

<template>
  <div class="flex flex-wrap items-center gap-x-32px gap-y-8px px-16px py-10px">
    <div class="flex-y-center gap-8px">
      <span class="text-secondary">到货日期</span>
      <ElDatePicker
        v-model="form.inboundDate"
        class="w-140px!"
        aria-label="到货日期"
        type="date"
        value-format="YYYY-MM-DD"
        :disabled="locked"
        :disabled-date="isFutureDay"
      />
    </div>
    <div v-if="unordered.length > 1" class="flex-y-center gap-8px">
      <span class="text-secondary">没下单的供应商</span>
      <SupplierSelect
        v-model="sharedSupplier"
        class="w-208px!"
        :groups="sharedGroups"
        aria-label="没下单的供应商"
        placeholder="一次选好"
        :disabled="locked"
        @update:model-value="setUnorderedSupplier"
      />
    </div>
    <div v-if="unplaced.length > 1" class="flex-y-center gap-8px">
      <span class="text-secondary">没选位置的放在</span>
      <ElSelect
        class="w-208px!"
        model-value=""
        aria-label="没选位置的放在"
        placeholder="一次选好"
        filterable
        :disabled="locked"
        @update:model-value="placeRows"
      >
        <ElOption v-for="item in sharedPlaces" :key="item.zoneId" :label="item.label" :value="item.zoneId" />
      </ElSelect>
    </div>
    <div v-if="!isDirect" class="flex flex-wrap items-center gap-8px" role="group" aria-label="批量填写仓库和库区">
      <span class="text-secondary">批量填库区</span>
      <ElSelect
        v-model="bulk.category"
        class="w-128px!"
        aria-label="批量分类"
        placeholder="全部分类"
        clearable
        value-on-clear=""
        :disabled="locked || !rows.length"
      >
        <ElOption v-for="category in bulkCategories" :key="category" :label="category" :value="category" />
      </ElSelect>
      <ElSelect
        v-model="bulk.warehouseId"
        class="w-144px!"
        aria-label="批量材料仓"
        placeholder="选择材料仓"
        :disabled="locked || !bulkWarehouses.length"
        @change="bulkWarehouseChanged"
      >
        <ElOption v-for="item in bulkWarehouses" :key="item.id" :label="item.warehouse_name" :value="item.id" />
      </ElSelect>
      <ElSelect
        v-model="bulk.zoneId"
        class="w-128px!"
        aria-label="批量库区"
        placeholder="选择库区"
        :disabled="locked || !bulk.warehouseId"
      >
        <ElOption v-for="item in bulkZones" :key="item.id" :label="item.zone_name" :value="item.id" />
      </ElSelect>
      <ElButton :disabled="!bulkReadyToApply" data-testid="apply-bulk-zone" @click="applyBulkZone">
        {{ bulkApplyLabel }}
      </ElButton>
      <span v-if="bulkWarehouseHint" class="bulk-warehouse-hint text-warning" role="status">
        {{ bulkWarehouseHint }}
      </span>
    </div>
  </div>
</template>
