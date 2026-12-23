<script setup lang="ts">
import { computed } from 'vue';
import type { SendSettingsPage } from '@/types/outreach';

/** 最近 14 天每个邮箱的发送效果 */
const props = defineProps<{ page: SendSettingsPage }>();

const mailboxNames = computed(() =>
  Object.fromEntries(props.page.mailboxes.map(item => [item.id, item.email_address]))
);
const percent = (value: number | null) => (value === null ? '—' : `${(value * 100).toFixed(1)}%`);
</script>

<template>
  <ElTable :data="page.stats" empty-text="最近 14 天没有发信" max-height="420">
    <ElTableColumn label="日期" prop="date" width="110" />
    <ElTableColumn label="发件地址" min-width="200" show-overflow-tooltip>
      <template #default="{ row }">{{ mailboxNames[row.mailbox_id] || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="发出" prop="sent" width="80" align="right" />
    <ElTableColumn label="硬退信" prop="bounced" width="80" align="right" />
    <ElTableColumn label="退信率" width="90" align="right">
      <template #default="{ row }">
        <span :class="{ 'text-danger': (row.bounce_rate ?? 0) > 0.05 }">{{ percent(row.bounce_rate) }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="退订" prop="unsubscribed" width="80" align="right" />
    <ElTableColumn label="回信" prop="replied" width="80" align="right" />
    <ElTableColumn label="有兴趣" prop="interested" width="80" align="right" />
    <ElTableColumn label="投诉" width="80" align="right">
      <template #default="{ row }">
        <span :class="{ 'text-danger': row.complaints > 0 }">{{ row.complaints }}</span>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
