<script setup lang="ts">
import { useRouter } from 'vue-router';
import CellLink from '@/components/list/cell-link.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { WorkbenchSummary } from '@/types/outreach';
import { leadTone, plainReason } from '../workbench-display';

defineProps<{ items: WorkbenchSummary['leads']['items'] }>();
const router = useRouter();
const auth = useAuthStore();
const companyRoute = (id: string) => ({ name: 'outreach-companies', query: { open: id } });
</script>

<template>
  <ElTable :data="items" row-key="id">
    <ElTableColumn label="客户" min-width="180">
      <template #default="{ row }">
        <div class="py-5px leading-18px">
          <CellLink :to="companyRoute(row.id)" :text="row.name" />
          <span class="block ellipsis-text text-12px text-secondary">
            {{ [row.country_code, row.website_domain].filter(Boolean).join(' · ') || '—' }}
          </span>
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="等级" width="60">
      <template #default="{ row }"><StatusTag :tone="leadTone(row.grade)" :label="row.grade" /></template>
    </ElTableColumn>
    <ElTableColumn label="评分" width="76" align="right">
      <template #default="{ row }">
        <span v-if="row.score !== null" :title="`有证据的维度满分 ${row.score_max}`">
          <strong class="font-600">{{ row.score }}</strong>
          <span class="text-12px text-secondary">/{{ row.score_max }}</span>
        </span>
        <template v-else>—</template>
      </template>
    </ElTableColumn>
    <ElTableColumn label="理由" min-width="240" show-overflow-tooltip>
      <template #default="{ row }">{{ plainReason(row.grade_reason) || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="156" align="center">
      <template #default="{ row }">
        <div class="flex-x-center gap-8px">
          <ElButton size="small" @click="router.push(companyRoute(row.id))">打开</ElButton>
          <ElButton
            v-if="auth.hasPermission('outreach.add_assistantthread')"
            size="small"
            type="primary"
            plain
            @click="router.push({ name: 'outreach-assistant', query: { scenario: 'research', company: row.id } })"
          >
            AI 背调
          </ElButton>
        </div>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
