<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue';
import { getDirectorOverview } from '@/api/workshopDirectorWorkbench';
import { onPageReturn } from '@/composables/usePageActive';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { useAuthStore } from '@/stores/auth';
import type { DirectorOverview, DirectorSelection, DirectorWorkshop } from '@/types/workshopDirectorWorkbench';
import { deadlineLabel, workshopName } from '@/views/workbench/WorkshopDirectorDisplay';
import MessagePanel from '../../components/message-panel.vue';
import { useRequest } from '../../components/use-request';
import WorkbenchFrame from '../../components/workbench-frame.vue';
import ActivityPanel from './activity-panel.vue';
import CalendarPanel from './calendar-panel.vue';
import DetailsDialog from './details-dialog.vue';
import DirectorFlow from './director-flow.vue';
import JobTable from './job-table.vue';

type Queue = keyof DirectorOverview['counts'];

const listTitles: Record<Queue, string> = {
  late: '排产已超期',
  today: '今天到期',
  planned: '已排产 · 待确认开工',
  working: '全部在制作业计划',
  completed: '已完成作业计划'
};

const auth = useAuthStore();
const requested = ref<DirectorWorkshop>();
const showRule = ref(false);
const selection = ref<DirectorSelection | null>(null);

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
  retry,
  refresh
} = useRequest(
  [() => auth.identityGeneration, requested],
  signal => getDirectorOverview(requested.value, signal),
  '加载车间工作台'
);
watch(overview, () => {
  selection.value = null;
  showRule.value = false;
});

// 去报工、改计划再回来：数字要是新的
onPageReturn(refresh);
onDeactivated(() => {
  selection.value = null;
});

/** 还没做完的计划：没开工的加上在做的 */
const unfinished = computed(() => {
  const counts = overview.value?.counts;
  return !counts || counts.planned === null || counts.working === null ? null : counts.planned + counts.working;
});

function openQueue(key: Queue) {
  selection.value = { kind: 'items', category: key, title: listTitles[key] };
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
        <p v-if="unfinished !== null" class="headline text-15px">
          <template v-if="unfinished">
            有
            <b class="font-600">{{ unfinished }}</b>
            项没做完
            <span v-if="overview.counts.late" class="text-danger">，{{ overview.counts.late }} 项已过期限</span>
          </template>
          <template v-else>没有要做的作业计划</template>
        </p>
      </template>
    </template>

    <template v-if="overview">
      <DirectorFlow :overview="overview" @select="openQueue" />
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
          同一生产任务单的同一工艺合为一项，完成进度按作业计划的报工次数计算，成品入库数量单独统计。当前在制是已报工、仍未完成的计划。“排产已超期”包括过了期限还没开工的计划。和“今天到期”都按在制计划统计。已排产但还没有报工的计划列在“待确认开工”。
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
