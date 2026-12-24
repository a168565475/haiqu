<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue';
import { AlarmClock, Brush, Clock, Promotion, RefreshLeft, ShoppingCart, Van, Warning } from '@element-plus/icons-vue';
import { getMerchandiserOverview } from '@/api/merchandiserWorkbench';
import { onPageReturn } from '@/composables/usePageActive';
import { useAuthStore } from '@/stores/auth';
import type { MerchandiserFollow, MerchandiserSelection, MerchandiserTodo } from '@/types/merchandiserWorkbench';
import FlowGroup from '../components/flow-group.vue';
import type { FlowStep } from '../components/flow-group.vue';
import MessagePanel from '../components/message-panel.vue';
import { useRequest } from '../components/use-request';
import WeekPanel from '../components/week-panel.vue';
import WorkbenchFrame from '../components/workbench-frame.vue';
import { shortDay } from '../components/workbench-text';
import ActivityOverview from './modules/activity-overview.vue';
import FirstTasks from './modules/first-tasks.vue';
import ItemsDialog from './modules/items-dialog.vue';

type Queue = MerchandiserTodo | MerchandiserFollow;
type Step = Omit<FlowStep<Queue>, 'count'>;

const watching: Step[] = [
  { key: 'past', title: '生产任务已过交期', unit: '张', icon: AlarmClock, tone: 'late', note: '任务还没完成' },
  { key: 'ordinary', title: '普通采购到货异常', unit: '行', icon: Warning, tone: 'late', note: '采购逾期没到齐' },
  { key: 'returns', title: '包材退货待处理', unit: '行', icon: RefreshLeft, tone: 'today' }
];
const packaging: Step[] = [
  { key: 'need', title: '包材待下单', unit: '项', icon: ShoppingCart, tone: 'today', note: '需求没买足' },
  { key: 'soon', title: '包材临近到货', unit: '行', icon: Van, tone: 'normal', note: '今天至未来三天' },
  { key: 'late', title: '包材逾期未到齐', unit: '行', icon: Clock, tone: 'late', note: '过了预计交期还有欠数' }
];
const printing: Step[] = [
  { key: 'unsent', title: '丝印待发', unit: '张', icon: Promotion, tone: 'normal' },
  { key: 'owing', title: '丝印厂待交', unit: '张', icon: Brush, tone: 'normal', note: '已发裁片还在丝印厂' }
];
const listTitles: Partial<Record<Queue, string>> = { ordinary: '普通采购逾期未到齐' };

const auth = useAuthStore();
const {
  data: summary,
  error,
  retry,
  refresh
} = useRequest([() => auth.identityGeneration], getMerchandiserOverview, '加载跟单工作台');
const selection = ref<MerchandiserSelection | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    selection.value = null;
  }
);

// 去下单、看完任务再回来：数字要是新的
onPageReturn(refresh);
onDeactivated(() => {
  selection.value = null;
});

const withCounts = (steps: Step[]) => steps.map(step => ({ ...step, count: summary.value?.counts[step.key] }));
const groups = computed(() => ({
  watching: withCounts(watching),
  packaging: withCounts(packaging),
  printing: withCounts(printing)
}));
const selectionKey = computed(() => {
  const { category, date, period, supplier_id: supplier } = selection.value ?? {};
  return [category, date, period, supplier].join('/');
});

function openQueue(key: Queue) {
  const item = [...watching, ...packaging, ...printing].find(step => step.key === key);
  if (item) selection.value = { category: key, title: listTitles[key] ?? item.title, unit: item.unit };
}

function openDay(date: string) {
  selection.value = { category: 'day', title: `${shortDay(date)} 交期任务`, date, unit: '张任务' };
}
</script>

<template>
  <WorkbenchFrame
    title="跟单工作台"
    :note="summary?.scope === 'ALL' ? '全部生产任务（跟单本人只看自己跟进的）' : '本人跟进的生产任务'"
    :date="summary?.as_of"
    :loading="!summary"
    :error="error"
    @retry="retry"
  >
    <template #heading>
      <p v-if="summary" class="headline text-15px">
        <span v-if="summary.counts.past" class="text-danger">
          <b class="font-600">{{ summary.counts.past }}</b>
          张任务已过交期
        </span>
        <template v-else>没有过了交期的任务</template>
        <template v-if="summary.counts.need">，{{ summary.counts.need }} 项包材还没买齐</template>
      </p>
    </template>
    <template v-if="summary">
      <FlowGroup title="要盯的" :steps="groups.watching" @select="openQueue" />
      <div class="chains">
        <FlowGroup title="包材走到哪一步" chain :steps="groups.packaging" @select="openQueue" />
        <FlowGroup title="丝印走到哪一步" chain :steps="groups.printing" @select="openQueue" />
      </div>
      <FirstTasks :overview="summary" @select="openQueue" />
      <ActivityOverview :key="auth.identityGeneration" @select="selection = $event">
        <WeekPanel
          title="未来七天任务交期"
          hint="按任务交期查看仍需跟进的生产任务"
          :days="summary.upcoming"
          :today="summary.as_of"
          unit="张任务"
          total-label="七天内到期"
          empty-text="未来七天没有到交期的任务。"
          @select="openDay"
        />
      </ActivityOverview>
      <ItemsDialog v-if="selection" :key="selectionKey" :selection="selection" @close="selection = null" />
    </template>
    <template #rail>
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>

<style scoped>
.chains {
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
}

@container workbench (max-width: 1000px) {
  .chains {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
