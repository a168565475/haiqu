<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import { createPage, createPermissions } from '@/views/outsourcing/order-list/create-docs';
import type { UnorderedCraft } from '@/types/menuTodos';
import type { SewingUnorderedTask } from '@/types/sewingOutsourcingWorkbench';
import ActionLink from '../../components/action-link.vue';
import { dayTag, dayTone } from '../../components/plan-pages';
import UrgentRow from '../../components/urgent-row.vue';
import { shortDay } from '../../components/workbench-text';

/** 还没开外协单的任务，一行一张，右边直接去开单；工作台和委外加工共用 */
const {
  tasks,
  asOf,
  craft = 'SEWING',
  guided
} = defineProps<{
  tasks: SewingUnorderedTask[];
  asOf: string;
  craft?: UnorderedCraft;
  /** 打开新建页后一步步带着填 */
  guided?: boolean;
}>();
const auth = useAuthStore();
const router = useRouter();
const canCreate = computed(() => auth.user?.is_superuser === true || auth.hasPermission(createPermissions[craft]));

const daysOf = (task: SewingUnorderedTask) =>
  Math.round((Date.parse(task.sewing_return_date) - Date.parse(asOf)) / 86_400_000);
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
  <UrgentRow
    v-for="task in tasks"
    :key="task.task_id"
    :tag="dayTag(daysOf(task))"
    :tone="dayTone(daysOf(task))"
    :title="title(task)"
    :note="detail(task)"
    @open="openTask(task)"
  >
    <template #action>
      <ActionLink v-if="canCreate" :to="createPage(craft, task, guided)" label="去开单" :subject="task.task_number" />
    </template>
  </UrgentRow>
</template>
