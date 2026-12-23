<script setup lang="ts">
import RowActions from '@/components/list/row-actions.vue';
import type { SystemParameter } from '@/types/referenceData';
import { formatParameterValue } from '../reference-text';

defineProps<{ parameters: SystemParameter[]; canEdit: boolean }>();
const emit = defineEmits<{ edit: [row: SystemParameter] }>();
</script>

<template>
  <ElTable :data="parameters" row-key="id">
    <ElTableColumn prop="chinese_name" label="参数" min-width="170" />
    <ElTableColumn label="当前草稿值" min-width="150">
      <template #default="{ row }">{{ formatParameterValue(row) }}</template>
    </ElTableColumn>
    <ElTableColumn prop="code" label="编码" min-width="240" show-overflow-tooltip />
    <ElTableColumn v-if="canEdit" label="操作" width="90" fixed="right">
      <template #default="{ row }">
        <RowActions
          :label="`${row.chinese_name}操作`"
          :actions="[{ key: 'edit', label: '编辑' }]"
          @select="emit('edit', row)"
        />
      </template>
    </ElTableColumn>
  </ElTable>
</template>
