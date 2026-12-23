<script setup lang="ts">
import { useRouter } from 'vue-router';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { WorkbenchMailbox } from '@/types/outreach';
import { mailboxStates } from '../workbench-display';

defineProps<{ mailboxes: WorkbenchMailbox[]; canSet: boolean }>();
const router = useRouter();
</script>

<template>
  <PagePanel title="发信邮箱" note="今天已发 / 上限">
    <template #actions>
      <ElButton v-if="canSet" link type="primary" @click="router.push({ name: 'outreach-send-settings' })">
        设置
      </ElButton>
    </template>
    <ul v-if="mailboxes.length" class="flex-col gap-8px">
      <li v-for="box in mailboxes" :key="box.id">
        <div class="flex-y-center gap-8px">
          <span class="min-w-0 flex-1 ellipsis-text" :title="box.email">{{ box.email }}</span>
          <span class="shrink-0 text-secondary">{{ box.sent_today }} / {{ box.daily_limit }}</span>
          <StatusTag class="shrink-0" v-bind="mailboxStates[box.state]" />
        </div>
        <p v-if="box.note" class="text-12px text-danger">{{ box.note }}</p>
      </li>
    </ul>
    <p v-else class="text-secondary">没有邮箱</p>
  </PagePanel>
</template>
