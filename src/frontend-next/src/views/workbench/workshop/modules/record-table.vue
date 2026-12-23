<script setup lang="ts">
import type { DirectorRecord } from '@/types/workshopDirectorWorkbench';
import { amount } from '@/views/workbench/WorkshopDirectorDisplay';

/** 报工或入库记录；drill 时单号可以点进作业计划 */
defineProps<{ records: DirectorRecord[]; drill?: boolean }>();
const emit = defineEmits<{ open: [id: string] }>();
</script>

<template>
  <ElTable :data="records" row-key="id" max-height="420">
    <ElTableColumn label="生产任务单号" min-width="130">
      <template #default="{ row }">
        <ElButton v-if="drill && row.job_id" link type="primary" @click="emit('open', row.job_id)">
          {{ row.task_number }}
        </ElButton>
        <span v-else class="font-500">{{ row.task_number }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn prop="date" label="日期" width="112" />
    <ElTableColumn label="单据号" min-width="130">
      <template #default="{ row }">{{ row.number || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="产品 / 工序" min-width="150">
      <template #default="{ row }">
        {{ row.product_name }}
        <small v-if="row.name && row.name !== row.product_name" class="block text-12px text-secondary">
          {{ row.name }}
        </small>
      </template>
    </ElTableColumn>
    <ElTableColumn label="数量" min-width="100" align="right">
      <template #default="{ row }">{{ amount(row.quantity, row.unit) }}</template>
    </ElTableColumn>
  </ElTable>
</template>
