<script setup lang="ts">
import StatusTag from '@/components/list/status-tag.vue';
import type { FactoryWork } from '@/types/factoryWork';
import { shanghaiDateTime } from '@/views/attendance/attendancePresentation';
import { workPriority, workStatus } from '@/views/tasks/factoryWorkPresentation';
import { workTone } from '../../status-tone';

/** 手机上的工作清单 */
defineProps<{ rows: FactoryWork[]; total: number; pageSize: number; loading: boolean; error: string }>();
const emit = defineEmits<{ retry: [] }>();
const page = defineModel<number>('page', { required: true });
</script>

<template>
  <div class="min-h-0 flex-1 overflow-auto px-12px pb-12px" :aria-busy="loading">
    <p v-if="error" class="py-24px text-center" role="alert">
      {{ error }}
      <ElButton link type="primary" @click="emit('retry')">重新加载</ElButton>
    </p>
    <p v-else-if="!rows.length" class="py-24px text-center text-secondary" role="status">
      {{ loading ? '正在加载工作安排…' : '没有符合条件的工作' }}
    </p>
    <RouterLink
      v-for="row in rows"
      :key="row.id"
      class="work-card"
      :to="{ name: 'factory-work-detail', params: { id: row.id } }"
    >
      <span class="flex items-start gap-8px">
        <strong class="min-w-0 flex-1 break-words font-600">{{ row.title }}</strong>
        <StatusTag :tone="workTone[row.status]" :label="workStatus[row.status]" />
      </span>
      <span class="text-secondary">{{ row.task_number || '—' }} · {{ row.number }}</span>
      <span class="text-secondary">
        {{ row.manager }} 安排给 {{ row.assignee }} · 优先级{{ workPriority[row.priority] }}
      </span>
      <span :class="row.overdue ? 'text-danger' : 'text-secondary'">
        截止 {{ shanghaiDateTime(row.due_at) }}{{ row.overdue ? '，已逾期' : '' }}
      </span>
    </RouterLink>
    <ElPagination
      v-if="total > pageSize"
      v-model:current-page="page"
      class="justify-center"
      :page-size="pageSize"
      :pager-count="5"
      :total="total"
      layout="prev, pager, next"
    />
  </div>
</template>

<style scoped>
.work-card {
  display: grid;
  gap: 4px;
  margin-bottom: 8px;
  padding: 12px 14px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  font-size: 13px;
}

.work-card strong {
  font-size: 15px;
}
</style>
