<script setup lang="ts">
import { useRouter } from 'vue-router';
import CellLink from '@/components/list/cell-link.vue';
import type { WorkbenchSummary } from '@/types/outreach';
import { ago } from '../workbench-display';

defineProps<{ items: WorkbenchSummary['review']['items'] }>();
const router = useRouter();
const reviewRoute = (id: string) => ({ name: 'outreach-sequence-review', params: { id } });
</script>

<template>
  <ElTable :data="items" row-key="id">
    <ElTableColumn label="客户" min-width="200">
      <template #default="{ row }"><CellLink :to="reviewRoute(row.id)" :text="row.company_name" /></template>
    </ElTableColumn>
    <ElTableColumn label="联系人" min-width="130" show-overflow-tooltip>
      <template #default="{ row }">{{ row.contact_name || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="收件邮箱" min-width="200" show-overflow-tooltip>
      <template #default="{ row }">{{ row.to_email || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="语言" width="64">
      <template #default="{ row }">{{ (row.language || 'en').toUpperCase() }}</template>
    </ElTableColumn>
    <ElTableColumn label="生成" width="96">
      <template #default="{ row }">{{ ago(row.created_at) }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="76" align="center">
      <template #default="{ row }">
        <ElButton size="small" type="primary" plain @click="router.push(reviewRoute(row.id))">审核</ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
