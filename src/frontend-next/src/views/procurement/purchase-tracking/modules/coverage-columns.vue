<script setup lang="ts">
import { materialSpecificationValue } from '@/utils/materialAttributes';
import { coverageQuantity } from '@/utils/purchaseTrackingQuantities';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseTrackingCoverage } from '@/types/purchaseTracking';
import { coverageTag, riskText } from '../tracking-display';

/** 采购提醒：未采购或未买足的材料 */
defineProps<{ showColors: boolean }>();

const asCoverage = (row: unknown) => row as PurchaseTrackingCoverage;
</script>

<template>
  <ElTableColumn label="规格" min-width="110" class-name="material-cell">
    <template #default="{ row }">{{ materialSpecificationValue(row) }}</template>
  </ElTableColumn>
  <ElTableColumn v-if="showColors" label="产品颜色" min-width="76">
    <template #default="{ row }">
      <TaskColorSummary :products="row.products" :quantity-label="row.quantity_label" />
    </template>
  </ElTableColumn>
  <ElTableColumn label="需求数量" min-width="76" align="right" class-name="material-cell">
    <template #default="{ row }">{{ coverageQuantity(asCoverage(row), 'required') }}</template>
  </ElTableColumn>
  <ElTableColumn label="已确认采购" min-width="84" align="right" class-name="material-cell">
    <template #default="{ row }">{{ coverageQuantity(asCoverage(row), 'purchased') }}</template>
  </ElTableColumn>
  <ElTableColumn label="待采购" min-width="76" align="right" class-name="material-cell">
    <template #default="{ row }">
      <span class="text-danger font-500">{{ coverageQuantity(asCoverage(row), 'remaining') }}</span>
    </template>
  </ElTableColumn>
  <ElTableColumn label="排产材料入库日" width="112">
    <template #default="{ row }">
      <StatusTag
        v-if="row.scheduled && !row.material_inbound_date"
        class="is-urgent"
        tone="waiting"
        label="缺日期"
        title="已排产但缺少材料入库日，无法计算最晚采购日"
        data-testid="schedule-date-missing"
      />
      <template v-else>{{ row.material_inbound_date || '未排产' }}</template>
    </template>
  </ElTableColumn>
  <ElTableColumn label="最晚采购日" width="94">
    <template #default="{ row }">
      <StatusTag
        v-if="row.scheduled && !row.latest_purchase_date"
        class="is-urgent"
        tone="waiting"
        :label="row.material_inbound_date ? '待核对' : '缺日期'"
        :title="riskText(asCoverage(row))"
        data-testid="purchase-date-missing"
      />
      <span
        v-else
        :class="{ 'text-danger font-500': row.purchase_days_remaining !== null && row.purchase_days_remaining <= 0 }"
      >
        {{ row.latest_purchase_date || '未排产' }}
      </span>
    </template>
  </ElTableColumn>
  <ElTableColumn label="采购单" min-width="80" show-overflow-tooltip>
    <template #default="{ row }">{{ row.group_status || '来源待核对' }}</template>
  </ElTableColumn>
  <ElTableColumn label="提醒" width="190" fixed="right">
    <template #default="{ row }">
      <StatusTag
        :tone="coverageTag(asCoverage(row)).tone"
        :label="coverageTag(asCoverage(row)).label"
        :class="{ 'is-urgent': coverageTag(asCoverage(row)).urgent }"
        :title="coverageTag(asCoverage(row)).label"
        data-testid="tracking-status"
      />
    </template>
  </ElTableColumn>
</template>
