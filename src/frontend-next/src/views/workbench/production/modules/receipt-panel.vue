<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardPayload } from '@/types/productionDashboard';
import SectionState from '../../components/section-state.vue';
import { quantity, readable, sectionMessage, shortDate } from '../presentation';
import ReceiptTable from './receipt-table.vue';
import SafeLink from './safe-link.vue';

/** 今日成品入库，以及还差多少没入库 */
const props = defineProps<{ data: ProductionDashboardPayload }>();
const section = computed(() => props.data.sections.receipts);
const receipts = computed(() => readable(section.value));
const note = computed(() => {
  const summary = receipts.value;
  if (!summary) return '';
  const range = `${shortDate(props.data.filters.production_date)}，${summary.today_count} 笔`;
  return `${range}；展示 ${summary.items.length} / ${summary.total} 笔`;
});
const gapText = computed(() => {
  if (receipts.value?.pending_state === 'FORBIDDEN') return '没有查看入库差额所需的任务权限';
  if (receipts.value?.pending_state === 'UNKNOWN') return '部分入库数量与单位口径待核实';
  return sectionMessage(section.value, '当前范围暂无成品入库差额');
});
</script>

<template>
  <PagePanel title="今日入库" :note="note" flush data-module="output">
    <template v-if="receipts" #actions>
      <RouterLink class="text-primary" to="/inventory/finished-goods?tab=records">查看入库记录</RouterLink>
    </template>
    <template v-if="receipts">
      <dl v-if="receipts.today_quantities.length" class="flex flex-wrap gap-x-24px gap-y-4px px-16px py-10px">
        <div v-for="(amount, index) in receipts.today_quantities" :key="index" class="flex gap-8px">
          <dt class="text-secondary">{{ amount.name || '成品' }}</dt>
          <dd class="font-600">{{ quantity(amount.quantity) }} {{ amount.unit }}</dd>
        </div>
      </dl>
      <ReceiptTable v-if="receipts.items.length" :items="receipts.items" />
      <SectionState v-else text="当日没有成品入库记录" />
    </template>
    <SectionState v-else :text="sectionMessage(section, '当日没有入库记录')" />

    <section class="border-t-1 border-line border-solid" data-testid="production-receipt-gaps">
      <h3 class="px-16px pt-10px font-600">
        成品入库待跟进
        <small class="ml-8px text-12px text-secondary font-400">差额不代表已经完工</small>
      </h3>
      <ElTable
        v-if="receipts?.pending_state !== 'FORBIDDEN' && receipts?.pending_products.length"
        class="mt-8px"
        :data="receipts.pending_products"
        row-key="product_line_id"
        max-height="300"
      >
        <ElTableColumn label="生产任务单号" min-width="116">
          <template #default="{ row }"><SafeLink :href="row.href" :text="row.task_number" /></template>
        </ElTableColumn>
        <ElTableColumn prop="name" label="产品" min-width="110" show-overflow-tooltip />
        <ElTableColumn label="已入库" min-width="84" align="right">
          <template #default="{ row }">{{ quantity(row.received) }} {{ row.unit }}</template>
        </ElTableColumn>
        <ElTableColumn label="待入库差额" min-width="110" align="right">
          <template #default="{ row }">
            {{ quantity(row.remaining) }} {{ row.unit }}
            <small v-if="row.state === 'UNKNOWN'" class="block text-12px text-warning">数量与单位口径待核实</small>
          </template>
        </ElTableColumn>
      </ElTable>
      <SectionState v-else :text="gapText" />
    </section>
  </PagePanel>
</template>
