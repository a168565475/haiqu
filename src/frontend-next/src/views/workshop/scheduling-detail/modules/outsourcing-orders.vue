<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatDate } from '@/utils/format';
import {
  formatScheduleMoney,
  formatScheduleQuantity,
  formatScheduleUnitPrice,
  groupScheduleOutsourcingOrders
} from '@/utils/scheduleExecution';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ScheduleOutsourcingOrderSummary, ScheduleProductExecution } from '@/types/scheduleExecution';
import { statusTone } from '../execution-text';

/** 本产品的外发单，每张单合并成一行 */
const props = defineProps<{ outsourcing: ScheduleProductExecution['outsourcing'] }>();
const router = useRouter();

const orders = computed(() =>
  groupScheduleOutsourcingOrders(props.outsourcing.allowed ? props.outsourcing.records : [])
);
/** 只有丝印会直送车缝，没有这个数据时不显示这一列 */
const showTransfers = computed(() => orders.value.some(row => row.transferred_quantity !== undefined));

const note = computed(() =>
  props.outsourcing.allowed ? `共 ${orders.value.length} 张，按当前生产任务及产品关联` : '按当前生产任务及产品关联'
);

const quantityColumns = [
  { key: 'planned_quantity', label: '计划加工量', unit: 'quantity_unit' },
  { key: 'dispatched_quantity', label: '实发数量', unit: 'dispatched_unit' },
  { key: 'received_quantity', label: '实收数量', unit: 'received_unit' }
] as const;

function quantityText(value: string | null, unit: string | null) {
  return unit === '多种单位' ? unit : formatScheduleQuantity(value, unit || '');
}

const priceText = (row: ScheduleOutsourcingOrderSummary) =>
  row.unit_price_status === 'MULTIPLE' ? '多种单价' : formatScheduleUnitPrice(row.unit_price);

function openOutsourcing(row: ScheduleOutsourcingOrderSummary) {
  router.push(`/workshop/outsourcing/tube/${encodeURIComponent(row.order_id)}`);
}
</script>

<template>
  <PagePanel title="本产品外发单" :note="note" flush data-testid="outsourcing-orders">
    <p v-if="!outsourcing.allowed" class="p-16px text-secondary">当前账号没有查看本产品外发记录的权限。</p>
    <ElTable v-else :data="orders" row-key="id" class="outsourcing-orders">
      <ElTableColumn label="外发单号" min-width="132">
        <template #default="{ row }">
          <span class="block">{{ row.order_number }}</span>
          <span class="block text-12px text-secondary">{{ row.craft_name || '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="加工厂" min-width="100">
        <template #default="{ row }">{{ row.factory_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn
        v-for="column in quantityColumns"
        :key="column.key"
        :label="column.label"
        min-width="88"
        align="right"
      >
        <template #default="{ row }">
          <span :data-field="column.key" :title="row.quantity_notes[column.key] || row.reason">
            {{ quantityText(row[column.key], row[column.unit]) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="showTransfers" label="直送车缝" min-width="88" align="right">
        <template #default="{ row }">
          <span data-field="transferred_quantity" :title="row.reason">
            {{ quantityText(row.transferred_quantity ?? null, row.received_unit) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="短少数量" min-width="80" align="right">
        <template #default="{ row }">
          <span data-field="shortage_quantity" :title="row.quantity_notes.shortage_quantity || row.reason">
            {{ quantityText(row.shortage_quantity, row.shortage_unit) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="加工单价" min-width="92" align="right">
        <template #default="{ row }">
          <span class="block" data-field="unit_price" :title="row.unit_price_note || row.reason">
            {{ priceText(row) }}
          </span>
          <span class="block text-12px text-secondary" :title="row.unit_price_note || row.price_unit">
            {{ row.price_unit || '—' }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="计划加工金额" min-width="104" align="right">
        <template #default="{ row }">
          <span data-field="planned_amount" :title="row.planned_amount_note || row.reason">
            {{ formatScheduleMoney(row.planned_amount) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="计划回货" min-width="92">
        <template #default="{ row }">{{ formatDate(row.expected_return_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" min-width="88">
        <template #default="{ row }">
          <StatusTag :label="row.status_display" :tone="statusTone(row.status)" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="64" fixed="right" align="center">
        <template #default="{ row }">
          <ElButton link type="primary" :aria-label="`查看外发单${row.order_number}`" @click="openOutsourcing(row)">
            查看
          </ElButton>
        </template>
      </ElTableColumn>
      <template #empty>当前生产任务及产品暂无关联外发记录。</template>
    </ElTable>
    <div v-if="outsourcing.allowed" class="px-16px py-8px text-12px text-secondary leading-20px empty:hidden">
      <p v-if="orders.length">
        每张外发单一行，仅合并本产品可见明细；数量按本产品单内明细同单位合计，不代表成品排产数；不同单位不混加。计划加工金额不代表结算金额，已结束不代表全部回齐。
      </p>
      <p v-if="outsourcing.planned_amount === null">部分外发数量、单价或金额不可用，暂不显示不完整合计。</p>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
@use './table';

.outsourcing-orders {
  @include table.compact;
}
</style>
