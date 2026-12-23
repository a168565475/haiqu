<script setup lang="ts">
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { NotificationRule } from '@/types/notifications';
import { scopeLabel } from '../rule-text';

defineProps<{
  rules: NotificationRule[];
  roleNames: (rule: NotificationRule) => string;
}>();
const emit = defineEmits<{ edit: [rule: NotificationRule] }>();
</script>

<template>
  <ElTable class="rules-table" :data="rules" row-key="event_code">
    <ElTableColumn prop="display_name" label="业务环节" min-width="180" show-overflow-tooltip />
    <ElTableColumn prop="name" label="模板" min-width="180" show-overflow-tooltip />
    <ElTableColumn label="接收角色" min-width="220" show-overflow-tooltip>
      <template #default="{ row }">{{ roleNames(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="接收范围" min-width="180" show-overflow-tooltip>
      <template #default="{ row }">{{ scopeLabel(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="状态" width="90">
      <template #default="{ row }">
        <StatusTag :tone="row.enabled ? 'done' : 'neutral'" :label="row.enabled ? '启用' : '停用'" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="版本" width="70">
      <template #default="{ row }">v{{ row.version }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="80" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`${row.display_name}操作`"
          :actions="[{ key: 'edit', label: '编辑' }]"
          @select="emit('edit', row)"
        />
      </template>
    </ElTableColumn>
  </ElTable>
</template>
