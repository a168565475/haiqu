<script setup lang="ts">
import { isFutureDay } from '../receiving-date';
import { useInboundFormContext } from '../form-context';

/** 到货日期，以及把同一个库区一次填到多行 */
const {
  form,
  locked,
  rows,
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
    <div class="flex flex-wrap items-center gap-8px" role="group" aria-label="批量填写仓库和库区">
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
