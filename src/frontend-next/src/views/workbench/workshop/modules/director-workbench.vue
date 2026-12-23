<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { getDirectorOverview } from '@/api/workshopDirectorWorkbench';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { useAuthStore } from '@/stores/auth';
import type { DirectorOverview, DirectorSelection, DirectorWorkshop } from '@/types/workshopDirectorWorkbench';
import { deadlineLabel, workshopName } from '@/views/workbench/WorkshopDirectorDisplay';
import MessagePanel from '../../components/message-panel.vue';
import type { TodoItem } from '../../components/todo-item';
import TodoStrip from '../../components/todo-strip.vue';
import { useRequest } from '../../components/use-request';
import WorkbenchFrame from '../../components/workbench-frame.vue';
import { useTrainingEntry } from '../use-training-entry';
import ActivityPanel from './activity-panel.vue';
import CalendarPanel from './calendar-panel.vue';
import DetailsDialog from './details-dialog.vue';
import JobTable from './job-table.vue';

type Queue = keyof DirectorOverview['counts'];

const queues: Array<Omit<TodoItem<Queue>, 'count'> & { listTitle: string }> = [
  { key: 'late', title: '排产已超期', listTitle: '排产已超期', unit: '项', tone: 'danger' },
  { key: 'today', title: '今天到期', listTitle: '今天到期', unit: '项', tone: 'warning' },
  { key: 'planned', title: '待确认开工', listTitle: '已排产 · 待确认开工', unit: '项', hint: '已排产，还没有报工' },
  { key: 'working', title: '当前在制', listTitle: '全部在制作业计划', unit: '项', hint: '已报工，还没有做完' },
  { key: 'completed', title: '已完成', listTitle: '已完成作业计划', unit: '项' }
];

const auth = useAuthStore();
const requested = ref<DirectorWorkshop>();
const showRule = ref(false);
const selection = ref<DirectorSelection | null>(null);
const showTraining = useTrainingEntry();

// 先清掉选过的车间再读取，换账号后才会按新账号自己的岗位加载
watch(
  () => auth.identityGeneration,
  () => {
    requested.value = undefined;
  }
);
const {
  data: overview,
  error,
  retry
} = useRequest(
  [() => auth.identityGeneration, requested],
  signal => getDirectorOverview(requested.value, signal),
  '加载车间工作台'
);
watch(overview, () => {
  selection.value = null;
  showRule.value = false;
});

const todos = computed(() =>
  queues.map(item => {
    const count = overview.value?.counts[item.key];
    return { ...item, count, hint: count === null ? '无查看权限' : item.hint };
  })
);

function openQueue(key: Queue) {
  const title = queues.find(item => item.key === key)?.listTitle ?? '';
  selection.value = { kind: 'items', category: key, title };
}
</script>

<template>
  <WorkbenchFrame title="车间主管工作台" :date="overview?.as_of" :loading="!overview" :error="error" @retry="retry">
    <template #heading>
      <template v-if="overview">
        <ElSelect
          v-if="overview.workshops.length > 1"
          class="workshop-select w-120px"
          aria-label="选择车间"
          :model-value="overview.workshop"
          @update:model-value="requested = $event"
        >
          <ElOption
            v-for="workshop in overview.workshops"
            :key="workshop"
            :value="workshop"
            :label="`${workshopName[workshop]}车间`"
          />
        </ElSelect>
        <span v-else class="current-workshop text-15px font-500">{{ workshopName[overview.workshop] }}车间</span>
      </template>
      <a v-if="showTraining" class="text-primary" href="/api/workshop-training/open/?device=desktop">新手引导</a>
    </template>

    <template v-if="overview">
      <TodoStrip title="需要跟进" :items="todos" @select="openQueue" />
      <JobTable :overview="overview" @open="id => (selection = { kind: 'detail', id })" @rule="showRule = true" />
      <CalendarPanel :key="overview.workshop" :overview="overview" @select="selection = $event" />

      <DetailsDialog v-if="selection" :selection="selection" :workshop="overview.workshop" @close="selection = null" />
      <AppWindowDialog
        v-if="showRule"
        v-model="showRule"
        title="在制和排产期限"
        :width="560"
        :min-width="300"
        :minimizable="false"
      >
        <p class="mb-8px">
          同一生产任务单的同一工艺合为一项，完成进度按作业计划的报工次数计算，成品入库数量单独统计。当前在制显示已报工、仍未完成的计划。“排产已超期”和“今天到期”都按在制计划统计。已排产但还没有报工的计划列在“待确认开工”。
        </p>
        <p>完工期限取排产的{{ deadlineLabel[overview.workshop] }}。当天显示“今天到期”，超过期限按自然日计数。</p>
      </AppWindowDialog>
    </template>
    <template #rail>
      <ActivityPanel
        v-if="overview"
        :key="overview.workshop"
        :workshop="overview.workshop"
        @select="selection = $event"
      />
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>
