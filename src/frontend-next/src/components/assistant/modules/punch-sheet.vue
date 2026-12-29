<script setup lang="ts">
import { computed, ref } from 'vue';
import { fetchPendingWorkReportOrders } from '@/api/workshopReporting';
import type { AssistantProposalItem } from '@/types/assistant';
import type { PendingWorkReportOrder } from '@/types/workshopReporting';

/** 一张单、一天的打卡报工：谁、哪道工序、报了多少 */
const props = defineProps<{ record: AssistantProposalItem['record'] }>();
const PAGE_SIZE = 100;
const order = ref<PendingWorkReportOrder>();

/** 接口按天给，一页一页找这张单 */
async function find(page = 1): Promise<PendingWorkReportOrder | undefined> {
  const { data, meta } = await fetchPendingWorkReportOrders(page, PAGE_SIZE, props.record.date);
  const found = data.find(row => row.task_id === props.record.id);
  return found || page * PAGE_SIZE >= meta.total ? found : find(page + 1);
}

/** 返回他看到的是哪一版；员工改过数就对不上 */
async function load() {
  order.value = undefined;
  order.value = await find();
  if (!order.value) throw new Error('这张单这一天没有等着核实的了。');
  return order.value.etag;
}
defineExpose({ load });

/** 一个人做几道的排在一起 */
const people = computed(() => {
  const found = new Map<string, PendingWorkReportOrder['rows']>();
  order.value?.rows.forEach(row => found.set(row.employee_id, [...(found.get(row.employee_id) ?? []), row]));
  return [...found.values()];
});
const lineOf = ({
  operation_name: step,
  display_name: part,
  production_line: line
}: PendingWorkReportOrder['rows'][number]) =>
  [step, part !== step && part, line && `${line} 线`].filter(Boolean).join(' · ');
</script>

<template>
  <ul v-if="order" aria-label="打卡报工明细">
    <li v-for="rows in people" :key="rows[0]!.employee_id" class="person">
      <strong class="font-500">{{ rows[0]!.employee_name }}</strong>
      <p v-for="row in rows" :key="row.id" class="flex justify-between gap-12px">
        <span class="min-w-0 break-words text-secondary">{{ lineOf(row) }}</span>
        <b class="shrink-0 font-600">{{ `${row.quantity} ${row.unit}` }}</b>
      </p>
    </li>
  </ul>
</template>

<style scoped lang="scss">
.person {
  padding: 8px 0;
  border-top: 1px solid var(--erp-color-border);
}
</style>
