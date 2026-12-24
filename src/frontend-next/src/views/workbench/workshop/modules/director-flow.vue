<script setup lang="ts">
import { computed } from 'vue';
import { AlarmClock, Calendar, CircleCheck, SetUp, VideoPlay } from '@element-plus/icons-vue';
import type { DirectorOverview } from '@/types/workshopDirectorWorkbench';
import FlowGroup from '../../components/flow-group.vue';
import type { FlowStep } from '../../components/flow-group.vue';
import { dayTag } from '../../components/plan-pages';

type Queue = keyof DirectorOverview['counts'];
type Step = Omit<FlowStep<Queue>, 'count' | 'unit'>;

/** 左边是要盯的，右边是本车间的计划走到哪一步 */
const props = defineProps<{ overview: DirectorOverview }>();
const emit = defineEmits<{ select: [key: Queue] }>();

const watching: Step[] = [
  { key: 'late', title: '排产已超期', icon: AlarmClock, tone: 'late' },
  { key: 'today', title: '今天到期', icon: Calendar, tone: 'today' }
];
const stages: Step[] = [
  { key: 'planned', title: '待确认开工', icon: VideoPlay, tone: 'normal', note: '已排产，还没有报工' },
  { key: 'working', title: '当前在制', icon: SetUp, tone: 'normal', note: '已报工，还没有做完' },
  { key: 'completed', title: '已完成', icon: CircleCheck, tone: 'normal' }
];

function waitOf(key: Queue) {
  const { late_stages: lateStages, urgent, counts } = props.overview;
  if (key === 'late') return counts.late && urgent?.length ? `最久${dayTag(urgent[0].days_remaining)}` : '';
  const late = key === 'planned' || key === 'working' ? lateStages?.[key] : 0;
  return late ? `${late} 项已过期限` : '';
}
const fill = (steps: Step[]) =>
  steps.map(step => ({ ...step, unit: '项', count: props.overview.counts[step.key], wait: waitOf(step.key) }));
const board = computed(() => ({ watching: fill(watching), stages: fill(stages) }));
</script>

<template>
  <div class="director-flow">
    <FlowGroup title="要盯的" :steps="board.watching" @select="emit('select', $event)" />
    <FlowGroup title="计划走到哪一步" chain :steps="board.stages" @select="emit('select', $event)" />
  </div>
</template>

<style scoped>
.director-flow {
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
}

@container workbench (max-width: 1080px) {
  .director-flow {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
