<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import PagePanel from '@/components/page/page-panel.vue';
import { useAuthStore } from '@/stores/auth';
import type { SewingUnorderedTask, SewingWorkbenchOverview } from '@/types/sewingOutsourcingWorkbench';
import ActionLink from '../../components/action-link.vue';
import { dayTag, dayTone } from '../../components/plan-pages';
import SectionState from '../../components/section-state.vue';
import UrgentRow from '../../components/urgent-row.vue';
import { shortDay } from '../../components/workbench-text';

/** 排产要外发车缝、系统里还没有外协单的任务 */
const props = defineProps<{ overview: SewingWorkbenchOverview }>();
const TOP = 6;
const auth = useAuthStore();
const router = useRouter();
const expanded = ref(false);
const tasks = computed(() => props.overview.unordered?.tasks ?? []);
const shown = computed(() => (expanded.value ? tasks.value : tasks.value.slice(0, TOP)));
const canCreate = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('outsourcing.add_outsourcingorder')
);
const note = computed(() => {
  const late = props.overview.unordered?.late;
  return `${tasks.value.length} 张${late ? `，${late} 张已过计划车缝回货日` : ''}`;
});

const daysOf = (task: SewingUnorderedTask) =>
  Math.round((Date.parse(task.sewing_return_date) - Date.parse(props.overview.as_of)) / 86_400_000);
const createPage = (task: SewingUnorderedTask) => ({
  name: 'workshop-outsourcing-tube-new',
  query: { category: 'cutting', schedule_product_id: task.schedule_product_id }
});
const openTask = (task: SewingUnorderedTask) =>
  router.push({ name: 'production-task-detail', params: { taskId: task.task_id } });
const title = (task: SewingUnorderedTask) => [task.task_number, task.products].filter(Boolean).join(' ');
const detail = (task: SewingUnorderedTask) =>
  [
    `${task.product_count} 款`,
    `计划 ${shortDay(task.sewing_return_date)} 车缝回货`,
    task.delivery_date ? `交期 ${shortDay(task.delivery_date)}` : ''
  ]
    .filter(Boolean)
    .join(' · ');
</script>

<template>
  <PagePanel title="该开还没开外协单" :note="note" class="unordered-tasks" flush>
    <template v-if="tasks.length > TOP" #actions>
      <ElButton link type="primary" :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? '收起' : `查看全部 ${tasks.length} 张` }}
      </ElButton>
    </template>
    <UrgentRow
      v-for="task in shown"
      :key="task.task_id"
      :tag="dayTag(daysOf(task))"
      :tone="dayTone(daysOf(task))"
      :title="title(task)"
      :note="detail(task)"
      @open="openTask(task)"
    >
      <template #action>
        <ActionLink v-if="canCreate" :to="createPage(task)" label="去开单" :subject="task.task_number" />
      </template>
    </UrgentRow>
    <SectionState v-if="!tasks.length" text="要外发车缝的任务都开过外协单了。" />
  </PagePanel>
</template>
