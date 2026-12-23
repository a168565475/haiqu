<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import PagePanel from '@/components/page/page-panel.vue';
import type { WorkbenchSummary } from '@/types/outreach';
import WeekChart from './week-chart.vue';

const props = defineProps<{ sending: WorkbenchSummary['sending'] }>();
const router = useRouter();

const sendPercent = computed(() => {
  const { capacity, sent_today: sent } = props.sending;
  return capacity ? Math.min(100, Math.round((sent / capacity) * 100)) : 0;
});
const facts = computed(() => [
  { label: '待发', value: props.sending.queued_today, bad: false },
  { label: '失败', value: props.sending.failed_today, bad: props.sending.failed_today > 0 },
  { label: '跟进中（位）', value: props.sending.active_sequences, bad: false }
]);
const weekTotals = computed(() =>
  props.sending.week.reduce((sum, day) => ({ sent: sum.sent + day.sent, replied: sum.replied + day.replied }), {
    sent: 0,
    replied: 0
  })
);
</script>

<template>
  <PagePanel title="今日发信">
    <template #actions>
      <ElButton link type="primary" @click="router.push({ name: 'outreach-outbound' })">明细</ElButton>
    </template>
    <p class="flex items-baseline gap-6px">
      已发
      <strong class="text-20px font-600 leading-28px">{{ sending.sent_today }}</strong>
      <span class="text-secondary">/ {{ sending.capacity }}</span>
      <span class="ml-auto text-secondary">{{ sendPercent }}%</span>
    </p>
    <ElProgress :percentage="sendPercent" :show-text="false" :stroke-width="6" aria-label="今日发信进度" />
    <dl class="grid grid-cols-3 mt-12px gap-12px">
      <div v-for="fact in facts" :key="fact.label">
        <dt class="text-12px text-secondary">{{ fact.label }}</dt>
        <dd class="text-16px font-600 leading-24px" :class="{ 'text-danger': fact.bad }">{{ fact.value }}</dd>
      </div>
    </dl>
    <p class="mt-12px flex justify-between border-t-1 border-line border-solid pt-10px text-secondary">
      <span>近 7 天</span>
      <span>发 {{ weekTotals.sent }} · 回 {{ weekTotals.replied }}</span>
    </p>
    <WeekChart :days="sending.week" />
  </PagePanel>
</template>
