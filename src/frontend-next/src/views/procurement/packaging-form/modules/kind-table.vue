<script setup lang="ts">
import type { KindRow } from '../use-packaging-kinds';

/** BOM 里没录的常用包材，一行一样，由跟单定加不加 */
defineProps<{ rows: KindRow[]; error: string; editable: boolean; canAdd: (taskId: string) => boolean }>();
const emit = defineEmits<{ add: [row: KindRow]; skip: [row: KindRow, skipped: boolean]; retry: [] }>();
</script>

<template>
  <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
    <ElButton link type="primary" @click="emit('retry')">重试</ElButton>
  </ElAlert>
  <ElTable v-if="rows.length" :data="rows" row-key="key">
    <ElTableColumn label="生产任务单" prop="taskNumber" width="180" />
    <ElTableColumn label="包材" prop="name" min-width="160" />
    <ElTableColumn label="状态" min-width="180">
      <template #default="{ row }">
        <span v-if="row.skippedBy" class="text-secondary">不要（{{ row.skippedBy }}）</span>
        <span v-else class="text-warning">BOM 没录</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="180">
      <template #default="{ row }">
        <ElButton v-if="row.skippedBy" link type="primary" :disabled="!editable" @click="emit('skip', row, false)">
          改回来
        </ElButton>
        <template v-else>
          <ElButton link type="primary" :disabled="!editable || !canAdd(row.taskId)" @click="emit('add', row)">
            加进来
          </ElButton>
          <ElButton link :disabled="!editable" @click="emit('skip', row, true)">这单不要</ElButton>
        </template>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
