<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardPayload } from '@/types/productionDashboard';
import { taskName } from '@/views/workbench/production/taskProgress';
import SectionState from '../../components/section-state.vue';
import { attentionTasks, concern, readable, sectionMessage } from '../presentation';
import SafeLink from './safe-link.vue';

/** 已暂停或过了交期、要先协调的任务 */
const props = defineProps<{
  section: ProductionDashboardPayload['sections']['tasks'];
  title: string;
  emptyText: string;
}>();
const rows = computed(() => attentionTasks(readable(props.section)?.items ?? []));
</script>

<template>
  <PagePanel :title="title" note="已暂停或交期已过" flush data-module="todo">
    <div v-for="task in rows" :key="task.id" class="attention-row px-16px py-10px">
      <span class="flex items-baseline gap-12px">
        <SafeLink :href="task.href" :text="task.task_number" />
        <span class="min-w-0 break-words">{{ taskName(task) }}</span>
      </span>
      <small class="block text-12px text-danger">{{ concern(task) }}</small>
    </div>
    <SectionState v-if="!rows.length" :text="sectionMessage(section, emptyText)" />
  </PagePanel>
</template>

<style scoped>
.attention-row + .attention-row {
  border-top: 1px solid var(--erp-color-border);
}
</style>
