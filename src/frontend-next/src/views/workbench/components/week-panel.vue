<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import SectionState from './section-state.vue';
import WeekTrend from './week-trend.vue';
import { dayRange } from './workbench-text';

/** 未来七天每天的单数和合计 */
const props = defineProps<{
  title: string;
  /** 统计口径 */
  hint: string;
  days: Array<{ date: string; count: number }>;
  today: string;
  unit: string;
  totalLabel: string;
  /** 七天都没有时显示的话，不画一条空线 */
  emptyText: string;
}>();
const emit = defineEmits<{ select: [date: string] }>();

const range = computed(() => (props.days.length ? dayRange(props.days[0].date, props.days.at(-1)!.date) : ''));
const total = computed(() => props.days.reduce((sum, day) => sum + day.count, 0));
</script>

<template>
  <PagePanel :title="title" :note="range">
    <SectionState v-if="!total" :text="emptyText" />
    <template v-else>
      <p class="mb-8px text-12px text-secondary">{{ hint }}</p>
      <WeekTrend :days="days" :today="today" :unit="unit" @select="emit('select', $event)" />
      <footer class="mt-10px flex justify-between border-t-1 border-line border-solid pt-10px">
        <span class="text-secondary">{{ totalLabel }}</span>
        <b class="font-600">{{ total }} {{ unit }}</b>
      </footer>
    </template>
  </PagePanel>
</template>
