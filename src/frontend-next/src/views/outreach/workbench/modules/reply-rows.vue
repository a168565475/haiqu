<script setup lang="ts">
import { useRouter } from 'vue-router';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { WorkbenchReply } from '@/types/outreach';
import { ago, replyTone } from '../workbench-display';

defineProps<{ items: WorkbenchReply[] }>();
const router = useRouter();
const auth = useAuthStore();
</script>

<template>
  <ElTable :data="items" row-key="id">
    <ElTableColumn label="客户" width="200" show-overflow-tooltip>
      <template #default="{ row }">
        <strong class="font-500">{{ row.company_name || row.from_name || row.from_address }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn label="判断" width="96">
      <template #default="{ row }">
        <StatusTag v-if="row.ai_label_text" :tone="replyTone(row.ai_label)" :label="row.ai_label_text" />
        <template v-else>—</template>
      </template>
    </ElTableColumn>
    <ElTableColumn label="内容" min-width="240" show-overflow-tooltip>
      <template #default="{ row }">{{ row.summary || row.subject }}</template>
    </ElTableColumn>
    <ElTableColumn label="收到" width="96">
      <template #default="{ row }">{{ ago(row.received_at) }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="auth.hasPermission('outreach.add_assistantthread')" label="操作" width="100" align="center">
      <template #default="{ row }">
        <ElButton
          size="small"
          type="primary"
          plain
          @click="router.push({ name: 'outreach-assistant', query: { inbound: row.id } })"
        >
          回复建议
        </ElButton>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
