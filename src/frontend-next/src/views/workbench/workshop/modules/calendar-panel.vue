<script setup lang="ts">
import { computed, ref } from 'vue';
import { getDirectorItems } from '@/api/workshopDirectorWorkbench';
import PagePanel from '@/components/page/page-panel.vue';
import type { DirectorOverview, DirectorSelection } from '@/types/workshopDirectorWorkbench';
import { deadlineLabel, shortDate, stageLabel } from '@/views/workbench/WorkshopDirectorDisplay';
import SectionState from '../../components/section-state.vue';
import { useRequest } from '../../components/use-request';
import WeekTrend from '../../components/week-trend.vue';

/** 未来七天每天要完工几项；点某一天在旁边看当天的计划 */
const props = defineProps<{ overview: DirectorOverview }>();
const emit = defineEmits<{ select: [selection: DirectorSelection] }>();
const PREVIEW = 2;
const day = ref(props.overview.as_of);
const chosen = computed(() => props.overview.upcoming.find(item => item.date === day.value));
const total = computed(() => props.overview.upcoming.reduce((sum, item) => sum + item.count, 0));

const {
  data: rows,
  error,
  retry
} = useRequest(
  [chosen],
  async signal => {
    if (!chosen.value?.count) return [];
    return (await getDirectorItems(props.overview.workshop, 'day', chosen.value.date, 1, signal, PREVIEW)).data;
  },
  '加载当日排程'
);

const openDay = () =>
  emit('select', { kind: 'items', category: 'day', date: day.value, title: `${day.value} 完工排程` });
const openWeek = () => emit('select', { kind: 'items', category: 'week', title: '未来七天完工排程' });
</script>

<template>
  <PagePanel title="未来七天完工排程" :note="`按${deadlineLabel[overview.workshop]}，共 ${total} 项`">
    <template #actions><ElButton link type="primary" @click="openWeek">查看七天排程</ElButton></template>
    <div class="calendar">
      <WeekTrend :days="overview.upcoming" :today="overview.as_of" :active="day" unit="项" @select="day = $event" />
      <div class="min-w-0">
        <header class="mb-4px flex items-center gap-8px">
          <strong class="font-600">{{ shortDate(day) }} 到期的产品计划</strong>
          <ElButton
            v-if="chosen && rows && chosen.count > rows.length"
            class="ml-auto"
            link
            type="primary"
            @click="openDay"
          >
            查看全部 {{ chosen.count }} 项
          </ElButton>
        </header>
        <SectionState v-if="error" :error="error" @retry="retry" />
        <SectionState v-else-if="!rows" loading text="正在加载排程…" />
        <SectionState v-else-if="!rows.length" text="当天没有待完工的产品计划。" />
        <button
          v-for="job in rows"
          :key="job.id"
          type="button"
          class="day-job"
          @click="emit('select', { kind: 'detail', id: job.id })"
        >
          <span class="min-w-0">
            <b class="font-500">{{ job.task_number }}</b>
            <small class="block text-12px text-secondary">
              {{ [job.product_name, job.craft_name].filter(Boolean).join(' · ') }}
            </small>
          </span>
          <small class="ml-auto shrink-0 text-12px text-secondary">{{ stageLabel[job.stage] }}</small>
        </button>
      </div>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.calendar {
  display: grid;
  gap: 24px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.day-job {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
  padding: 8px 0;
  border-top: 1px solid var(--erp-color-border);
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;

  &:hover {
    background: var(--erp-color-hover);
  }
}

@container (max-width: 760px) {
  .calendar {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
