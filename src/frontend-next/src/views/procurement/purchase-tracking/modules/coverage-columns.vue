<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import { coverageQuantity } from '@/utils/purchaseTrackingQuantities';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseTrackingCoverage } from '@/types/purchaseTracking';
import { bomTimingText, coverageTag, riskText } from '../tracking-display';
import type { TrackingItem } from '../tracking-display';
import MaterialCell from './material-cell.vue';

/** 采购提醒：未采购或未买足的材料 */
defineProps<{ showColors: boolean }>();
const emit = defineEmits<{ showMaterial: [row: TrackingItem, cell: HTMLElement]; hideMaterial: [] }>();

const asCoverage = (row: unknown) => row as PurchaseTrackingCoverage;
</script>

<template>
  <ElTableColumn prop="task_number" label="生产订单 / 产品" width="160" fixed="left">
    <template #default="{ row }">
      <div data-testid="tracking-order">
        <div class="ellipsis-text font-500" :title="row.task_number">{{ row.task_number }}</div>
        <div class="ellipsis-text text-secondary" :title="row.product_name || '产品待核对'">
          {{ row.product_name || '产品待核对' }}
        </div>
        <div class="ellipsis-text text-12px text-secondary" :title="bomTimingText(asCoverage(row))">
          BOM创建：{{ formatDateTime(row.bom_created_at) }}
        </div>
      </div>
    </template>
  </ElTableColumn>
  <ElTableColumn label="订单交期" width="94">
    <template #default="{ row }">
      <template v-if="row.order_delivery_date">{{ row.order_delivery_date }}</template>
      <StatusTag
        v-else
        class="is-urgent"
        tone="waiting"
        label="缺交期"
        title="订单交期未填写，需核对补充"
        data-testid="order-date-missing"
      />
    </template>
  </ElTableColumn>
  <ElTableColumn label="品名 / 规格" min-width="120" class-name="material-cell">
    <template #default="{ row }">
      <MaterialCell
        :row="asCoverage(row)"
        @show="emit('showMaterial', asCoverage(row), $event)"
        @hide="emit('hideMaterial')"
      />
    </template>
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
  <ElTableColumn label="采购需求" min-width="80" show-overflow-tooltip>
    <template #default="{ row }">{{ row.group_status || '来源待核对' }}</template>
  </ElTableColumn>
  <ElTableColumn label="提醒" width="146" fixed="right">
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
