<script setup lang="ts">
import { computed } from 'vue';
import { formatOutsourcingMoney } from '@/utils/outsourcingPrices';
import { tubeMaterialColumn } from '@/utils/tubeOutsourcing';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import TubeOutsourcingDetailTable from '@/components/outsourcing/TubeOutsourcingDetailTable.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { useOrderDetailContext } from '../detail-context';
import { dateText, metersText, numberText } from '../order-text';

/** 批次单的外发明细：办理经过在表格上方，合计在下方 */
const {
  detail,
  source,
  cutting,
  printTracking,
  warehouse,
  quantityUnit,
  state,
  hasDispatched,
  phaseText,
  statusNote,
  locationLabel,
  columns,
  locked,
  loadDetail
} = useOrderDetailContext();

const rows = computed(() => detail.value?.lines || []);
const lifecycle = computed(() => {
  const order = detail.value;
  if (hasDispatched.value) {
    return [
      { label: '实际发出日期', value: order?.actual_dispatch_date },
      { label: '发出经办人', value: order?.dispatched_by_name }
    ];
  }
  if (state.value !== 'CANCELLED') return [];
  return [
    { label: '取消日期', value: dateText(order?.cancelled_at) },
    { label: '取消人', value: order?.cancelled_by_name },
    { label: '取消备注', value: order?.cancel_remark }
  ];
});
</script>

<template>
  <PagePanel class="flex-none" title="外发明细" :note="locationLabel" flush>
    <template #actions>
      <span class="batch-state text-secondary">{{ statusNote }}</span>
      <ElButton :disabled="locked" @click="loadDetail">刷新</ElButton>
    </template>
    <dl v-if="lifecycle.length" class="batch-lifecycle flex flex-wrap gap-x-32px gap-y-4px px-16px py-8px">
      <div v-for="item in lifecycle" :key="item.label" class="min-w-0 flex gap-8px">
        <dt class="flex-none text-secondary">{{ item.label }}</dt>
        <dd class="min-w-0 break-words">{{ item.value || '—' }}</dd>
      </div>
    </dl>
    <TubeOutsourcingDetailTable
      class="batch-lines"
      :columns="columns"
      :rows="rows"
      :empty="`此外发单没有${cutting ? '裁片' : '管材'}明细`"
    >
      <template #cell-part_name="{ row }">
        <ProcessingMaterialDetails :materials="row">{{ row.part_name || '—' }}</ProcessingMaterialDetails>
      </template>
      <template #cell-shape="{ row }">{{ tubeMaterialColumn(row, 'shape') }}</template>
      <template #cell-thickness="{ row }">{{ tubeMaterialColumn(row, 'thickness') }}</template>
      <template #cell-spray_color="{ row }">{{ tubeMaterialColumn(row, 'spray_color') }}</template>
      <template #cell-quantity="{ row }">
        <strong class="font-600">{{ numberText(row.quantity) }}</strong>
      </template>
      <template #cell-pieces_per_bar="{ row }">{{ numberText(row.pieces_per_bar) }}</template>
      <template #cell-raw_bar_length_m="{ row }">{{ metersText(row.raw_bar_length_m) }}</template>
      <template #cell-stock_quantity="{ row }">{{ numberText(row.stock_quantity) }}</template>
      <template #cell-meters="{ row }">{{ metersText(row.meters) }}</template>
      <template #cell-unit_area_sqm="{ row }">{{ formatOutsourcingMoney(row.unit_area_sqm, '—') }}</template>
      <template #cell-line_area_sqm="{ row }">{{ formatOutsourcingMoney(row.line_area_sqm, '—') }}</template>
      <template #cell-price_unit="{ row }">{{ row.price_unit === 'SQUARE_METER' ? '按㎡' : '按支' }}</template>
      <template #cell-unit_price="{ row }">
        {{ formatOutsourcingMoney(row.unit_price) }}
        <template v-if="!cutting">元/{{ row.price_unit === 'SQUARE_METER' ? '㎡' : '支' }}</template>
      </template>
      <template #cell-planned_amount="{ row }">{{ formatOutsourcingMoney(row.planned_amount) }}</template>
    </TubeOutsourcingDetailTable>
    <footer
      v-if="!printTracking"
      class="batch-totals flex flex-wrap items-baseline gap-x-24px gap-y-4px px-16px py-10px"
    >
      <span>
        {{ phaseText.footer }}
        <strong>{{ numberText(detail?.total_quantity) }}</strong>
        {{ quantityUnit }}
        <span class="text-secondary">
          · {{ rows.length }} 个部位
          <template v-if="source === 'RAW_PIPE'">
            · {{ numberText(detail?.total_stock_quantity) }} 根 / {{ metersText(detail?.total_meters) }} 米
          </template>
        </span>
      </span>
      <span v-if="!warehouse && !cutting">
        喷塑总面积
        <strong>{{ formatOutsourcingMoney(detail?.total_area_sqm, '—') }}</strong>
        ㎡
      </span>
      <span v-if="!warehouse">
        计划加工金额
        <strong>{{ formatOutsourcingMoney(detail?.planned_amount) }}</strong>
        元
      </span>
      <span class="ml-auto text-secondary">只读查看 · 发出与回货在委外总单中办理</span>
    </footer>
  </PagePanel>
</template>

<style scoped>
.batch-totals strong {
  color: var(--erp-color-brand);
  font-size: 16px;
  font-weight: 600;
}
</style>
